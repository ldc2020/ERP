from os import environ
from pathlib import Path

import orjson
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_password_hash
from app.models import system
from app.models.base import Model
from app.models.company import CompanyProfile
from app.models.module import SystemModule, SystemModuleMenu, SystemPresetRole
from app.modules.presets import install_preset_roles
from app.modules.registry import enabled_modules, install_modules


class InitializeData:
    SCRIPT_DIR = Path.joinpath(settings.BASE_DIR, "scripts", "initialize", "data")
    SEED_MODELS = (
        system.DeptModel,
        system.UserModel,
        system.MenuModel,
        system.PositionModel,
        system.RoleModel,
        system.OperationLogModel,
        system.RoleDeptsModel,
        system.RoleMenusModel,
        system.UserPositionsModel,
        system.UserRolesModel,
    )

    def run(self) -> None:
        if not settings.SQL_DB_ENABLE:
            return

        modules = enabled_modules()  # 先校验模块依赖，配置错误时不改动数据库
        engine = create_engine(settings.SQL_DB_URL.unicode_string().replace("+asyncpg", "", 1))
        notes = []
        try:
            with engine.begin() as connection:
                connection.execute(text("SELECT pg_advisory_xact_lock(39571202)"))
                Model.metadata.create_all(
                    connection,
                    tables=[model.__table__ for model in self.SEED_MODELS] + [
                        CompanyProfile.__table__, SystemModule.__table__,
                        SystemModuleMenu.__table__, SystemPresetRole.__table__,
                    ],
                )

                with Session(bind=connection) as session:
                    if session.scalar(select(system.UserModel.id).limit(1)) is None:
                        for model in self.SEED_MODELS:
                            records = self._seed_records(model)
                            session.add_all(model(**record) for record in records)
                            session.flush()
                            self._restart_sequence(session, model)
                        notes.append("写入初始账号、菜单与角色")
                    else:
                        notes.append("已有账号，保留现有账号、菜单与授权")

                    notes += install_modules(session, modules)
                    notes += install_preset_roles(session, {module.key for module in modules})
        finally:
            engine.dispose()

        for note in notes:
            print(note)
        print("数据初始化完成。启用模块：" + "、".join(module.name for module in modules))

    def _seed_records(self, model) -> list[dict]:
        if model is system.UserModel:
            username = environ.get("ADMIN_USERNAME", "").strip()
            password = environ.get("ADMIN_PASSWORD", "")
            if not username or len(username) > 150:
                raise ValueError("Set ADMIN_USERNAME to a username of 1–150 characters.")
            if len(password) < 12 or len(password.encode("utf-8")) > 72:
                raise ValueError("Set ADMIN_PASSWORD to at least 12 characters and at most 72 UTF-8 bytes.")
            return [{
                "id": 1,
                "username": username,
                "password": get_password_hash(password),
                "name": "系统管理员",
                "dept_id": 1,
                "is_superuser": True,
            }]

        path = self.SCRIPT_DIR / f"{model.__tablename__}.json"
        return orjson.loads(path.read_bytes()) if path.exists() else []

    @staticmethod
    def _restart_sequence(session: Session, model) -> None:
        for column in model.__table__.columns:
            if column.autoincrement is True:
                next_value = (session.scalar(select(func.max(column))) or 0) + 1
                sequence = f"{model.__tablename__}_{column.name}_seq"
                session.execute(text(f"ALTER SEQUENCE {sequence} RESTART WITH {next_value}"))
                break
