from app.modules.manifest import MenuDef, Migration, ModuleManifest


def _tables():
    from app.modules.basedata.models import Goods, NumberSequence, Partner, Unit, Warehouse
    return NumberSequence, Unit, Goods, Partner, Warehouse


def _regroup(session):
    from app.modules.menus import regroup_menu
    regroup_menu(session, "basedata", "root", "section", order=4)


def _page(key: str, name: str, order: int, permission: str) -> tuple[MenuDef, MenuDef]:
    route = "".join(part.capitalize() for part in key.split("_"))
    return (
        MenuDef(
            key=key, name=name, type=2, parent="root", order=order, permission=f"{permission}:query",
            route_name=f"Basedata{route}", route_path=f"/basedata/{key}",
            component_path=f"modules/basedata/pages/{key}",
        ),
        MenuDef(key=f"{key}_manage", name=f"维护{name}", type=3, parent=key, permission=f"{permission}:manage"),
    )


manifest = ModuleManifest(
    key="basedata",
    name="基础资料",
    description="商品、计量单位、往来单位和仓库",
    router="app.modules.basedata.router:router",
    prefix="/basedata",
    tables=_tables,
    version=2,
    migrations=(
        Migration(2, "基础资料归入进销存板块", _regroup, after_menus=True),
    ),
    menus=(
        # 进销存板块：基础资料、采购、库存及智能进货共用的顶层目录。由基础资料声明，
        # 其他模块都依赖它，用 "basedata:section" 挂在下面。
        MenuDef(
            key="section", name="进销存", type=1, icon="ShopOutlined", order=10,
            route_name="Trade", route_path="/trade", redirect="/purchase/receipts",
        ),
        MenuDef(
            key="root", name="基础资料", type=1, icon="DatabaseOutlined", order=4, parent="section",
            route_name="Basedata", route_path="/basedata", redirect="/basedata/goods",
        ),
        *_page("goods", "商品", 1, "basedata:goods"),
        *_page("units", "计量单位", 2, "basedata:unit"),
        *_page("partners", "往来单位", 3, "basedata:partner"),
        *_page("warehouses", "仓库", 4, "basedata:warehouse"),
    ),
)
