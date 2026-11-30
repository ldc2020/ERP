from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError

from app.core.dependencies import AuthPermission, get_current_user
from app.core.router_class import OperationLogRoute
from app.modules.basedata.models import Goods, Partner, Unit, Warehouse
from app.modules.common import bad_request, conflict, forbidden, next_number, not_found, permissions_of
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


router = APIRouter(route_class=OperationLogRoute, tags=["基础资料"])

# 业务模块的权限前缀；拥有其中任一权限的员工可以读取启用中的基础资料下拉选项。
BUSINESS_PREFIXES = ("basedata:", "purchase:", "inventory:", "sales:", "finance:")


class _Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    available: bool = True
    description: Optional[str] = Field(default=None, max_length=1000)


class UnitInput(_Input):
    name: str = Field(min_length=1, max_length=20)


class GoodsInput(_Input):
    code: Optional[str] = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=100)
    spec: Optional[str] = Field(default=None, max_length=100)
    unit_id: int = Field(gt=0)


class PartnerInput(_Input):
    code: Optional[str] = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    is_customer: bool = False
    is_supplier: bool = False
    contact: Optional[str] = Field(default=None, max_length=50)
    phone: Optional[str] = Field(default=None, max_length=50)
    address: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def check_role(self):
        if not (self.is_customer or self.is_supplier):
            raise ValueError("请至少选择客户或供应商")
        return self


class WarehouseInput(_Input):
    code: Optional[str] = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=100)
    address: Optional[str] = Field(default=None, max_length=500)


def _iso(value) -> Optional[str]:
    return value.isoformat() if value else None


def _common(record) -> dict:
    return {
        "id": record.id,
        "available": record.available,
        "description": record.description,
        "created_at": _iso(record.created_at),
        "updated_at": _iso(record.updated_at),
    }


async def _goods_rows(auth: Auth, records: list[Goods]) -> list[dict]:
    unit_ids = {record.unit_id for record in records}
    units = {
        unit.id: unit.name
        for unit in await auth.session.scalars(select(Unit).where(Unit.id.in_(unit_ids)))
    } if unit_ids else {}
    locked = await _goods_with_stock(auth, [record.id for record in records])
    return [{
        **_common(record), "code": record.code, "name": record.name, "spec": record.spec,
        "unit_id": record.unit_id, "unit_name": units.get(record.unit_id), "unit_locked": record.id in locked,
    } for record in records]


async def _goods_with_stock(auth: Auth, goods_ids: list[int]) -> set[int]:
    """已有库存流水的商品锁定基础单位。库存模块未安装时没有流水表。"""

    if not goods_ids or await auth.session.scalar(text("SELECT to_regclass('inventory_ledger')")) is None:
        return set()
    rows = await auth.session.execute(
        text("SELECT DISTINCT goods_id FROM inventory_ledger WHERE goods_id = ANY(:ids)"), {"ids": goods_ids},
    )
    return {row[0] for row in rows}


@dataclass(frozen=True)
class Entity:
    path: str
    label: str
    model: Any
    schema: type[BaseModel]
    permission: str
    code_prefix: Optional[str]
    search_columns: tuple[str, ...]
    serialize: Callable[[Auth, list], Awaitable[list[dict]]]
    validate: Optional[Callable[[Auth, BaseModel, Any], Awaitable[None]]] = None


def _plain_serializer(*fields: str):
    async def serialize(auth: Auth, records: list) -> list[dict]:
        return [{**_common(record), **{field: getattr(record, field) for field in fields}} for record in records]
    return serialize


async def _validate_goods(auth: Auth, data: GoodsInput, record: Optional[Goods]) -> None:
    unit = await auth.session.get(Unit, data.unit_id)
    if unit is None:
        raise bad_request("计量单位不存在")
    if record is None or record.unit_id != data.unit_id:
        if not unit.available:
            raise bad_request("计量单位已停用")
    if record is not None and record.unit_id != data.unit_id and await _goods_with_stock(auth, [record.id]):
        raise conflict("该商品已有库存流水，不能再修改基础单位")


ENTITIES = (
    Entity("units", "计量单位", Unit, UnitInput, "basedata:unit", None, ("name",), _plain_serializer("name")),
    Entity("goods", "商品", Goods, GoodsInput, "basedata:goods", "SP", ("code", "name", "spec"), _goods_rows, _validate_goods),
    Entity(
        "partners", "往来单位", Partner, PartnerInput, "basedata:partner", "WL", ("code", "name", "contact", "phone"),
        _plain_serializer("code", "name", "is_customer", "is_supplier", "contact", "phone", "address"),
    ),
    Entity(
        "warehouses", "仓库", Warehouse, WarehouseInput, "basedata:warehouse", "CK", ("code", "name"),
        _plain_serializer("code", "name", "address"),
    ),
)


async def _unique_code(auth: Auth, entity: Entity, code: Optional[str], record_id: Optional[int]) -> Optional[str]:
    if entity.code_prefix is None:
        return None
    model = entity.model
    if code:
        clash = select(model.id).where(model.code == code)
        if record_id is not None:
            clash = clash.where(model.id != record_id)
        if await auth.session.scalar(clash) is not None:
            raise conflict(f"{entity.label}编号 {code} 已存在")
        return code
    for _ in range(1000):
        candidate = await next_number(auth.session, entity.code_prefix)
        if await auth.session.scalar(select(model.id).where(model.code == candidate)) is None:
            return candidate
    raise conflict("无法生成编号，请手动填写")


async def _unique_unit_name(auth: Auth, name: str, record_id: Optional[int]) -> None:
    clash = select(Unit.id).where(Unit.name == name)
    if record_id is not None:
        clash = clash.where(Unit.id != record_id)
    if await auth.session.scalar(clash) is not None:
        raise conflict(f"计量单位 {name} 已存在")


def _register(entity: Entity) -> None:
    model = entity.model
    query_access = AuthPermission([f"{entity.permission}:query"])
    manage_access = AuthPermission([f"{entity.permission}:manage"])

    async def list_records(
        keyword: str = "", available: Optional[bool] = None, auth: Auth = Depends(query_access),
    ) -> SuccessResponse:
        statement = select(model)
        if keyword.strip():
            pattern = f"%{keyword.strip()}%"
            statement = statement.where(or_(*(getattr(model, column).ilike(pattern) for column in entity.search_columns)))
        if available is not None:
            statement = statement.where(model.available.is_(available))
        order = (model.code,) if entity.code_prefix else (model.name,)
        records = list(await auth.session.scalars(statement.order_by(*order, model.id)))
        return SuccessResponse(await entity.serialize(auth, records))

    async def save(data: BaseModel, auth: Auth, record=None) -> dict:
        values = data.model_dump()
        for key, value in list(values.items()):
            if isinstance(value, str) and not value:
                values[key] = None
        if entity.validate:
            await entity.validate(auth, data, record)
        if model is Unit:
            await _unique_unit_name(auth, values["name"], record.id if record else None)
        if entity.code_prefix:
            if record is not None and not values.get("code"):
                values["code"] = record.code  # 修改时未填编号则保留原编号
            values["code"] = await _unique_code(auth, entity, values.get("code"), record.id if record else None)
        if record is None:
            record = model(**values)
            auth.session.add(record)
        else:
            for key, value in values.items():
                setattr(record, key, value)
        await auth.session.flush()
        await auth.session.refresh(record)
        return (await entity.serialize(auth, [record]))[0]

    async def create_record(data: entity.schema, auth: Auth = Depends(manage_access)) -> SuccessResponse:
        return SuccessResponse(await save(data, auth), msg="创建成功")

    async def update_record(record_id: int, data: entity.schema, auth: Auth = Depends(manage_access)) -> SuccessResponse:
        record = await auth.session.get(model, record_id, with_for_update=True)
        if record is None:
            raise not_found(f"{entity.label}不存在")
        return SuccessResponse(await save(data, auth, record), msg="保存成功")

    async def delete_record(record_id: int, auth: Auth = Depends(manage_access)) -> SuccessResponse:
        record = await auth.session.get(model, record_id, with_for_update=True)
        if record is None:
            raise not_found(f"{entity.label}不存在")
        try:
            async with auth.session.begin_nested():
                await auth.session.delete(record)
                await auth.session.flush()
        except IntegrityError:
            raise conflict(f"该{entity.label}已被引用，不能删除，可以改为停用")
        return SuccessResponse(msg="删除成功")

    for function, name in (
        (list_records, "list"), (create_record, "create"), (update_record, "update"), (delete_record, "delete"),
    ):
        function.__name__ = f"{name}_{entity.path}"

    router.add_api_route(f"/{entity.path}", list_records, methods=["GET"], summary=f"查询{entity.label}")
    router.add_api_route(f"/{entity.path}", create_record, methods=["POST"], summary=f"新建{entity.label}")
    router.add_api_route(f"/{entity.path}/{{record_id}}", update_record, methods=["PUT"], summary=f"修改{entity.label}")
    router.add_api_route(f"/{entity.path}/{{record_id}}", delete_record, methods=["DELETE"], summary=f"删除{entity.label}")


for _entity in ENTITIES:
    _register(_entity)


async def business_access(auth: Auth = Depends(get_current_user)) -> Auth:
    if auth.user.is_superuser or any(
        permission.startswith(BUSINESS_PREFIXES) for permission in permissions_of(auth)
    ):
        return auth
    raise forbidden()


@router.get("/options", summary="基础资料下拉选项")
async def options(auth: Auth = Depends(business_access)) -> SuccessResponse:
    units = {unit.id: unit.name for unit in await auth.session.scalars(select(Unit))}
    goods = await auth.session.scalars(select(Goods).where(Goods.available.is_(True)).order_by(Goods.code))
    warehouses = await auth.session.scalars(
        select(Warehouse).where(Warehouse.available.is_(True)).order_by(Warehouse.code)
    )
    partners = list(await auth.session.scalars(
        select(Partner).where(Partner.available.is_(True)).order_by(Partner.code)
    ))
    active_units = await auth.session.scalars(select(Unit).where(Unit.available.is_(True)).order_by(Unit.name))
    return SuccessResponse({
        "units": [{"id": unit.id, "name": unit.name} for unit in active_units],
        "goods": [{
            "id": item.id, "code": item.code, "name": item.name, "spec": item.spec,
            "unit_id": item.unit_id, "unit_name": units.get(item.unit_id),
        } for item in goods],
        "warehouses": [{"id": item.id, "code": item.code, "name": item.name} for item in warehouses],
        "suppliers": [{"id": item.id, "code": item.code, "name": item.name} for item in partners if item.is_supplier],
        "customers": [{"id": item.id, "code": item.code, "name": item.name} for item in partners if item.is_customer],
    })
