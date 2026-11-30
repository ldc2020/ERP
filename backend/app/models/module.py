from sqlalchemy import BIGINT, Boolean, Column, DateTime, ForeignKey, Integer, String, func

from app.models.base import Model


class SystemModule(Model):
    """每个模块在本实例中已安装的版本与启用状态。"""

    __tablename__ = "system_module"

    key = Column(String(50), primary_key=True)
    version = Column(Integer, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    installed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class SystemModuleMenu(Model):
    """模块菜单的稳定键。菜单被管理员删除后保留空引用，升级时不再重建。"""

    __tablename__ = "system_module_menu"

    module_key = Column(String(50), primary_key=True)
    menu_key = Column(String(50), primary_key=True)
    menu_id = Column(BIGINT, ForeignKey("system_menu.id", ondelete="SET NULL"), nullable=True, index=True)


class SystemPresetRole(Model):
    """预置岗位只创建一次，之后由管理员维护。"""

    __tablename__ = "system_preset_role"

    key = Column(String(50), primary_key=True)
    role_id = Column(BIGINT, ForeignKey("system_role.id", ondelete="SET NULL"), nullable=True)
