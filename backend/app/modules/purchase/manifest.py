from app.modules.manifest import MenuDef, Migration, ModuleManifest


def _tables():
    from app.modules.purchase.models import Receipt, ReceiptLine
    return Receipt, ReceiptLine


def _regroup(session):
    from app.modules.menus import regroup_menu
    regroup_menu(session, "purchase", "root", "basedata:section", order=2)


manifest = ModuleManifest(
    key="purchase",
    name="采购",
    description="采购收货单：采购员录草稿，仓管确认入库",
    router="app.modules.purchase.router:router",
    prefix="/purchase",
    depends=("basedata", "inventory"),
    tables=_tables,
    version=2,
    migrations=(Migration(2, "采购归入进销存板块", _regroup, after_menus=True),),
    menus=(
        MenuDef(
            key="root", name="采购", type=1, icon="ShoppingCartOutlined", order=2, parent="basedata:section",
            route_name="Purchase", route_path="/purchase", redirect="/purchase/receipts",
        ),
        MenuDef(
            key="receipts", name="采购收货", type=2, parent="root", order=1, permission="purchase:receipt:query",
            route_name="PurchaseReceipts", route_path="/purchase/receipts",
            component_path="modules/purchase/pages/receipts",
        ),
        MenuDef(key="receipt_create", name="录入收货单", type=3, parent="receipts", permission="purchase:receipt:create"),
        MenuDef(key="receipt_confirm", name="确认收货", type=3, parent="receipts", permission="purchase:receipt:confirm"),
        MenuDef(key="receipt_reverse", name="冲销收货单", type=3, parent="receipts", permission="purchase:receipt:reverse"),
        MenuDef(key="receipt_price", name="查看及录入采购价格", type=3, parent="receipts", permission="purchase:receipt:price"),
    ),
)
