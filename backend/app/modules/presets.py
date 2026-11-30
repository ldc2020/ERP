"""贸易公司常见岗位。初始化时各创建一次，之后完全由管理员维护。"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.m2m import RoleMenusModel
from app.models.module import SystemModuleMenu, SystemPresetRole
from app.models.system import MenuModel, RoleModel


WORKPLACE = ("dashboard:workplace:query",)


@dataclass(frozen=True)
class PresetRole:
    key: str
    name: str
    order: int
    requires: tuple[str, ...]
    permissions: tuple[str, ...]
    description: str


PRESET_ROLES = (
    PresetRole(
        key="purchaser", name="采购员", order=10, requires=("basedata", "inventory", "purchase"),
        permissions=WORKPLACE + (
            "purchase:receipt:query", "purchase:receipt:create", "purchase:receipt:price",
            "basedata:goods:query", "basedata:partner:query", "basedata:warehouse:query",
            "inventory:balance:query", "intake:job:use", "intake:job:create_master",
        ),
        description="录入采购收货单并填写采购价格，查看库存结存",
    ),
    PresetRole(
        key="warehouse_keeper", name="仓管员", order=11, requires=("basedata", "inventory", "purchase"),
        permissions=WORKPLACE + (
            "purchase:receipt:query", "purchase:receipt:confirm",
            "inventory:balance:query", "inventory:ledger:query",
            "inventory:opening:query", "inventory:opening:manage", "inventory:opening:confirm",
            "basedata:goods:query", "basedata:warehouse:query",
        ),
        description="核对实物后确认收货，维护期初库存，查看结存与流水；看不到采购价格",
    ),
    PresetRole(
        key="business_manager", name="业务负责人", order=12, requires=("basedata", "inventory", "purchase"),
        permissions=WORKPLACE + (
            "purchase:receipt:query", "purchase:receipt:price", "purchase:receipt:reverse",
            "inventory:balance:query", "inventory:ledger:query", "inventory:opening:query",
            "basedata:goods:query", "basedata:unit:query", "basedata:partner:query", "basedata:warehouse:query",
        ),
        description="查看全部采购与库存数据，负责冲销已确认的错误单据",
    ),
)


def install_preset_roles(session: Session, enabled: set[str]) -> list[str]:
    notes = []
    done = set(session.scalars(select(SystemPresetRole.key)))
    disabled_menus = set(session.scalars(select(SystemModuleMenu.menu_id).where(
        SystemModuleMenu.module_key.not_in(enabled), SystemModuleMenu.menu_id.is_not(None),
    )))
    menus = {menu.id: menu for menu in session.scalars(select(MenuModel))}

    for preset in PRESET_ROLES:
        if preset.key in done or not set(preset.requires) <= enabled:
            continue
        existing = session.scalar(select(RoleModel.id).where(RoleModel.name == preset.name))
        if existing is not None:
            # 管理员已有同名岗位，保留原有授权。
            session.add(SystemPresetRole(key=preset.key, role_id=existing))
            continue

        granted = set()
        for menu in menus.values():
            if menu.permission in preset.permissions and menu.id not in disabled_menus:
                current = menu
                while current is not None and current.id not in granted:
                    granted.add(current.id)
                    current = menus.get(current.parent_id)
        role = RoleModel(
            name=preset.name, order=preset.order, data_scope=1, available=True, description=preset.description,
        )
        session.add(role)
        session.flush()
        session.add_all(RoleMenusModel(role_id=role.id, menu_id=menu_id) for menu_id in sorted(granted))
        session.add(SystemPresetRole(key=preset.key, role_id=role.id))
        notes.append(f"创建预置岗位 {preset.name}")
    session.flush()
    return notes
