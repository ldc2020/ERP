from app.modules.manifest import ModuleManifest


def _tables():
    from app.modules.workplace.models import Assignment, PersonalTask
    return PersonalTask, Assignment


manifest = ModuleManifest(
    key="workplace",
    name="工作台",
    router="app.modules.workplace.router:router",
    prefix="/workplace",
    tables=_tables,
    optional=False,
)
