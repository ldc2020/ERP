from app.modules.manifest import MenuDef, Migration, ModuleManifest


def _tables():
    from app.modules.inventory.models import Balance, Ledger, Opening, OpeningLine, OpeningMark
    return Balance, Ledger, Opening, OpeningLine, OpeningMark


def _regroup(session):
    from app.modules.menus import regroup_menu
    regroup_menu(session, "inventory", "root", "basedata:section", order=3)


manifest = ModuleManifest(
    key="inventory",
    name="库存",
    description="分仓结存、库存流水和期初库存",
    router="app.modules.inventory.router:router",
    prefix="/inventory",
    depends=("basedata",),
    tables=_tables,
    version=2,
    migrations=(Migration(2, "库存归入进销存板块", _regroup, after_menus=True),),
    menus=(
        MenuDef(
            key="root", name="库存", type=1, icon="InboxOutlined", order=3, parent="basedata:section",
            route_name="Inventory", route_path="/inventory", redirect="/inventory/balances",
        ),
        MenuDef(
            key="balances", name="分仓结存", type=2, parent="root", order=1, permission="inventory:balance:query",
            route_name="InventoryBalances", route_path="/inventory/balances",
            component_path="modules/inventory/pages/balances",
        ),
        MenuDef(
            key="ledger", name="库存流水", type=2, parent="root", order=2, permission="inventory:ledger:query",
            route_name="InventoryLedger", route_path="/inventory/ledger",
            component_path="modules/inventory/pages/ledger",
        ),
        MenuDef(
            key="openings", name="期初库存", type=2, parent="root", order=3, permission="inventory:opening:query",
            route_name="InventoryOpenings", route_path="/inventory/openings",
            component_path="modules/inventory/pages/openings",
        ),
        MenuDef(key="opening_manage", name="维护期初库存", type=3, parent="openings", permission="inventory:opening:manage"),
        MenuDef(key="opening_confirm", name="确认期初库存", type=3, parent="openings", permission="inventory:opening:confirm"),
    ),
)
