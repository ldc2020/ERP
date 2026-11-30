from app.modules.manifest import MenuDef, ModuleManifest


def _tables():
    from app.modules.basedata.models import Goods, NumberSequence, Partner, Unit, Warehouse
    return NumberSequence, Unit, Goods, Partner, Warehouse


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
    menus=(
        MenuDef(
            key="root", name="基础资料", type=1, icon="DatabaseOutlined", order=10,
            route_name="Basedata", route_path="/basedata", redirect="/basedata/goods",
        ),
        *_page("goods", "商品", 1, "basedata:goods"),
        *_page("units", "计量单位", 2, "basedata:unit"),
        *_page("partners", "往来单位", 3, "basedata:partner"),
        *_page("warehouses", "仓库", 4, "basedata:warehouse"),
    ),
)
