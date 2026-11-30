"""模块登记、启用校验和升级安装。

新增模块：在模块目录写 manifest.py，然后加入 MANIFESTS（依赖排在前面）。
"""

from functools import lru_cache
from importlib import import_module
from typing import Iterable, Optional, Sequence

from fastapi import APIRouter
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.base import Model
from app.models.module import SystemModule, SystemModuleMenu
from app.models.system import MenuModel
from app.modules.basedata.manifest import manifest as basedata
from app.modules.chat.manifest import manifest as chat
from app.modules.intake.manifest import manifest as intake
from app.modules.inventory.manifest import manifest as inventory
from app.modules.manifest import ModuleManifest
from app.modules.menus import menu_id_of, split_ref
from app.modules.purchase.manifest import manifest as purchase
from app.modules.workplace.manifest import manifest as workplace


MANIFESTS: tuple[ModuleManifest, ...] = (chat, workplace, basedata, inventory, purchase, intake)


def _check_catalog(manifests: Sequence[ModuleManifest]) -> None:
    seen = set()
    for manifest in manifests:
        if manifest.key in seen:
            raise ValueError(f"模块标识重复：{manifest.key}")
        for dependency in manifest.depends:
            if dependency not in seen:
                raise ValueError(f"模块 {manifest.key} 的依赖 {dependency} 必须先登记")
        seen.add(manifest.key)


_check_catalog(MANIFESTS)


def resolve_modules(
    requested: Optional[str], manifests: Sequence[ModuleManifest] = MANIFESTS,
) -> list[ModuleManifest]:
    """requested 为空时启用全部模块；否则为逗号分隔的可选模块标识，核心模块始终启用。"""

    by_key = {manifest.key: manifest for manifest in manifests}
    if requested is None:
        wanted = set(by_key)
    else:
        wanted = {key.strip() for key in requested.split(",") if key.strip()}
        unknown = wanted - set(by_key)
        if unknown:
            raise ValueError(f"未知模块：{'、'.join(sorted(unknown))}")
        wanted |= {manifest.key for manifest in manifests if not manifest.optional}

    for key in sorted(wanted):
        missing = [dependency for dependency in by_key[key].depends if dependency not in wanted]
        if missing:
            raise ValueError(f"模块 {key} 依赖 {'、'.join(missing)}，请一并启用")
    return [manifest for manifest in manifests if manifest.key in wanted]


@lru_cache(maxsize=1)
def enabled_modules() -> tuple[ModuleManifest, ...]:
    from app.core.config import settings

    return tuple(resolve_modules(settings.ERP_MODULES))


def enabled_keys() -> set[str]:
    return {manifest.key for manifest in enabled_modules()}


def load_router(manifest: ModuleManifest) -> APIRouter:
    module_path, attribute = manifest.router.split(":")
    return getattr(import_module(module_path), attribute)


def build_module_router(manifests: Iterable[ModuleManifest]) -> APIRouter:
    router = APIRouter()
    for manifest in manifests:
        router.include_router(load_router(manifest), prefix=manifest.prefix)
    return router


async def hidden_menu_ids(session: AsyncSession) -> set[int]:
    """未启用模块的菜单 ID。旧实例尚未执行初始化升级时没有登记表，视为没有模块菜单。"""

    if await session.scalar(text("SELECT to_regclass('system_module_menu')")) is None:
        return set()
    rows = await session.scalars(select(SystemModuleMenu.menu_id).where(
        SystemModuleMenu.module_key.not_in(enabled_keys()),
        SystemModuleMenu.menu_id.is_not(None),
    ))
    return set(rows)


def module_tables(manifests: Iterable[ModuleManifest]) -> list:
    return [model.__table__ for manifest in manifests for model in manifest.tables()]


def install_modules(session: Session, enabled: Sequence[ModuleManifest]) -> list[str]:
    """为已启用模块建表、执行未完成的迁移并补齐菜单。返回给运维看的变更说明。"""

    notes = []
    connection = session.connection()
    installed = {row.key: row for row in session.scalars(select(SystemModule))}
    enabled_set = {manifest.key for manifest in enabled}

    for manifest in enabled:
        tables = module_tables([manifest])
        row = installed.get(manifest.key)
        if row is None and tables and inspect(connection).has_table(tables[0].name):
            # 模块清单出现之前就建好表的实例（如早期的聊天），按版本 1 登记后照常升级。
            row = SystemModule(key=manifest.key, version=1, enabled=True)
            session.add(row)
            session.flush()
        Model.metadata.create_all(connection, tables=tables)
        pending = []
        if row is None:
            session.add(SystemModule(key=manifest.key, version=manifest.version, enabled=True))
            notes.append(f"安装模块 {manifest.name}（版本 {manifest.version}）")
        else:
            if row.version > manifest.version:
                raise ValueError(
                    f"数据库中的模块 {manifest.key} 版本为 {row.version}，高于当前程序的 {manifest.version}，请使用新版程序"
                )
            pending = [
                migration for migration in sorted(manifest.migrations, key=lambda item: item.version)
                if row.version < migration.version
            ]
            for migration in pending:
                if not migration.after_menus:
                    migration.run(session)
                    notes.append(f"升级模块 {manifest.name} 至版本 {migration.version}：{migration.description}")
            if not row.enabled:
                notes.append(f"重新启用模块 {manifest.name}")
            row.version = manifest.version
            row.enabled = True
        session.flush()
        added = _sync_menus(session, manifest)
        if added:
            notes.append(f"为模块 {manifest.name} 新增 {added} 个菜单或权限")
        for migration in pending:
            if migration.after_menus:
                migration.run(session)
                notes.append(f"升级模块 {manifest.name} 至版本 {migration.version}：{migration.description}")
        session.flush()

    for key, row in installed.items():
        if key not in enabled_set and row.enabled:
            row.enabled = False
            notes.append(f"停用模块 {key}，保留其数据表与历史记录")
    session.flush()
    return notes


def _sync_menus(session: Session, manifest: ModuleManifest) -> int:
    known = {
        row.menu_key: row.menu_id
        for row in session.scalars(select(SystemModuleMenu).where(SystemModuleMenu.module_key == manifest.key))
    }
    added = 0
    for menu in manifest.menus:
        if menu.key in known:
            continue
        parent_id = parent_name = None
        if menu.parent is not None:
            parent_module, parent_key = split_ref(manifest.key, menu.parent)
            if parent_module == manifest.key:
                parent_id = known.get(parent_key)
            else:
                parent_id = menu_id_of(session, parent_module, parent_key)
            parent_record = session.get(MenuModel, parent_id) if parent_id is not None else None
            parent_id = parent_record.id if parent_record is not None else None
            parent_name = parent_record.name if parent_record is not None else None
            if parent_id is None:
                # 管理员删除了上级菜单，下级权限也不再自动创建。
                session.add(SystemModuleMenu(module_key=manifest.key, menu_key=menu.key, menu_id=None))
                known[menu.key] = None
                continue
        record = MenuModel(
            name=menu.name, type=menu.type, icon=menu.icon, order=menu.order,
            permission=menu.permission, route_name=menu.route_name, route_path=menu.route_path,
            component_path=menu.component_path, redirect=menu.redirect, hidden=menu.hidden,
            parent_id=parent_id, parent_name=parent_name, available=True, cache=False,
        )
        session.add(record)
        session.flush()
        session.add(SystemModuleMenu(module_key=manifest.key, menu_key=menu.key, menu_id=record.id))
        known[menu.key] = record.id
        added += 1
    session.flush()
    return added
