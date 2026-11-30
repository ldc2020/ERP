"""模块清单的数据结构。每个业务模块在自己的 manifest.py 中声明一份。"""

from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class MenuDef:
    """模块菜单。key 在模块内稳定不变，菜单显示名称和顺序可以由管理员调整。"""

    key: str
    name: str
    type: int  # 1 目录，2 页面，3 按钮
    # 同模块菜单写 key；挂到依赖模块的菜单下写 "模块:key"，例如 "basedata:section"。
    parent: Optional[str] = None
    permission: str = ""
    route_name: Optional[str] = None
    route_path: Optional[str] = None
    component_path: Optional[str] = None
    redirect: Optional[str] = None
    icon: str = ""
    order: int = 1
    hidden: bool = False


@dataclass(frozen=True)
class Migration:
    """升级已有实例时执行的步骤；新实例直接按最新表结构建表，不执行迁移。"""

    version: int
    description: str
    run: Callable[[Session], None]
    after_menus: bool = False  # True 时在补齐本模块菜单之后执行，可以引用新加的菜单


@dataclass(frozen=True)
class ModuleManifest:
    key: str
    name: str
    router: str  # "包路径:变量名"，按需导入
    prefix: str
    tables: Callable[[], Sequence[type]] = lambda: ()
    depends: tuple[str, ...] = ()
    menus: tuple[MenuDef, ...] = ()
    version: int = 1
    migrations: tuple[Migration, ...] = ()
    optional: bool = True  # False 表示核心模块，始终启用
    description: str = ""

    def __post_init__(self):
        keys = [menu.key for menu in self.menus]
        if len(keys) != len(set(keys)):
            raise ValueError(f"模块 {self.key} 的菜单键重复")
        known = set()
        for menu in self.menus:
            if menu.parent is not None and ":" in menu.parent:
                module = menu.parent.split(":", 1)[0]
                if module not in self.depends:
                    raise ValueError(f"模块 {self.key} 的菜单 {menu.key} 挂在 {menu.parent} 下，须依赖模块 {module}")
            elif menu.parent is not None and menu.parent not in known:
                raise ValueError(f"模块 {self.key} 的菜单 {menu.key} 必须排在父菜单 {menu.parent} 之后")
            known.add(menu.key)
        for migration in self.migrations:
            if not 1 < migration.version <= self.version:
                raise ValueError(f"模块 {self.key} 的迁移版本 {migration.version} 超出范围")
