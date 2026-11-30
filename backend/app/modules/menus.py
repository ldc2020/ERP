"""模块菜单的稳定键查找与升级时的菜单归组。"""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.m2m import RoleMenusModel
from app.models.module import SystemModuleMenu
from app.models.system import MenuModel


def split_ref(module_key: str, ref: str) -> tuple[str, str]:
    """菜单引用 "key" 指本模块，"模块:key" 指其他模块。"""

    if ":" in ref:
        module, key = ref.split(":", 1)
        return module, key
    return module_key, ref


def menu_id_of(session: Session, module_key: str, menu_key: str) -> Optional[int]:
    return session.scalar(select(SystemModuleMenu.menu_id).where(
        SystemModuleMenu.module_key == module_key, SystemModuleMenu.menu_key == menu_key,
    ))


def regroup_menu(session: Session, module_key: str, menu_key: str, parent_ref: str, order: int) -> bool:
    """把仍在顶层的模块菜单挂到新的上级目录下。

    管理员已经移动过（不在顶层）或删除了相关菜单时不做改动。持有本模块任一菜单的角色
    同时获得上级目录的授权，否则前端会因父级缺失而丢弃这些菜单。
    """

    parent_module, parent_key = split_ref(module_key, parent_ref)
    menu = session.get(MenuModel, menu_id_of(session, module_key, menu_key) or 0)
    parent = session.get(MenuModel, menu_id_of(session, parent_module, parent_key) or 0)
    if menu is None or parent is None or menu.parent_id is not None:
        return False
    menu.parent_id = parent.id
    menu.parent_name = parent.name
    menu.order = order

    module_menu_ids = select(SystemModuleMenu.menu_id).where(
        SystemModuleMenu.module_key == module_key, SystemModuleMenu.menu_id.is_not(None),
    )
    holders = set(session.scalars(select(RoleMenusModel.role_id).where(
        RoleMenusModel.menu_id.in_(module_menu_ids),
    )))
    granted = set(session.scalars(select(RoleMenusModel.role_id).where(RoleMenusModel.menu_id == parent.id)))
    for role_id in sorted(holders - granted):
        session.add(RoleMenusModel(role_id=role_id, menu_id=parent.id))
    session.flush()
    return True
