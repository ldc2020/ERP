from app.modules.manifest import MenuDef, ModuleManifest


def _tables():
    from app.modules.intake.models import IntakeImage, IntakeJob, IntakeUsage
    return IntakeJob, IntakeImage, IntakeUsage


manifest = ModuleManifest(
    key="intake",
    name="智能进货",
    description="拍送货单，AI 识别后核对生成采购收货单",
    router="app.modules.intake.router:router",
    prefix="/intake",
    depends=("basedata", "inventory", "purchase"),
    tables=_tables,
    menus=(
        MenuDef(
            key="jobs", name="智能进货", type=2, parent="basedata:section", order=1, permission="intake:job:use",
            route_name="IntakeJobs", route_path="/intake/jobs",
            component_path="modules/intake/pages/jobs",
        ),
        MenuDef(key="create_master", name="识别时新建商品与供应商", type=3, parent="jobs", permission="intake:job:create_master"),
    ),
)
