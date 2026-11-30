from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.modules.basedata.models import Goods, Unit, Warehouse
from app.modules.basedata.service import load_goods, names_by_id, require_warehouse
from app.modules.common import bad_request, conflict, next_number, not_found, quantity_text, today_period
from app.modules.documents import CONFIRMED, DRAFT, STATUS_LABELS, Quantity, iso, user_names
from app.modules.inventory.models import Balance, Ledger, Opening, OpeningLine, OpeningMark
from app.modules.inventory.service import SOURCE_LABELS, Movement, apply_movements
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


router = APIRouter(route_class=OperationLogRoute, tags=["库存"])


@router.get("/balances", summary="分仓结存")
async def balances(
    warehouse_id: Optional[int] = None,
    goods_id: Optional[int] = None,
    keyword: str = "",
    include_zero: bool = False,
    auth: Auth = Depends(AuthPermission(["inventory:balance:query"])),
) -> SuccessResponse:
    statement = select(
        Balance.warehouse_id, Warehouse.code.label("warehouse_code"), Warehouse.name.label("warehouse_name"),
        Balance.goods_id, Goods.code.label("goods_code"), Goods.name.label("goods_name"),
        Goods.spec.label("goods_spec"), Unit.name.label("unit_name"), Balance.quantity, Balance.updated_at,
    ).join(Warehouse, Warehouse.id == Balance.warehouse_id).join(Goods, Goods.id == Balance.goods_id).join(
        Unit, Unit.id == Goods.unit_id,
    )
    if warehouse_id:
        statement = statement.where(Balance.warehouse_id == warehouse_id)
    if goods_id:
        statement = statement.where(Balance.goods_id == goods_id)
    if keyword.strip():
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(or_(Goods.name.ilike(pattern), Goods.code.ilike(pattern), Goods.spec.ilike(pattern)))
    if not include_zero:
        statement = statement.where(Balance.quantity != 0)
    rows = await auth.session.execute(statement.order_by(Warehouse.code, Goods.code))
    return SuccessResponse([{
        **row, "quantity": quantity_text(row["quantity"]), "updated_at": iso(row["updated_at"]),
    } for row in rows.mappings()])


@router.get("/ledger", summary="库存流水")
async def ledger(
    warehouse_id: Optional[int] = None,
    goods_id: Optional[int] = None,
    source_no: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    auth: Auth = Depends(AuthPermission(["inventory:ledger:query"])),
) -> SuccessResponse:
    conditions = []
    if warehouse_id:
        conditions.append(Ledger.warehouse_id == warehouse_id)
    if goods_id:
        conditions.append(Ledger.goods_id == goods_id)
    if source_no.strip():
        conditions.append(Ledger.source_no.ilike(f"%{source_no.strip()}%"))
    total = await auth.session.scalar(select(func.count()).select_from(Ledger).where(*conditions))
    rows = (await auth.session.execute(select(
        Ledger, Warehouse.name.label("warehouse_name"), Goods.code.label("goods_code"), Goods.name.label("goods_name"),
        Goods.spec.label("goods_spec"), Unit.name.label("unit_name"),
    ).join(Warehouse, Warehouse.id == Ledger.warehouse_id).join(Goods, Goods.id == Ledger.goods_id).join(
        Unit, Unit.id == Goods.unit_id,
    ).where(*conditions).order_by(Ledger.id.desc()).offset((page - 1) * page_size).limit(page_size))).all()
    operators = await user_names(auth.session, [row.Ledger.operator_id for row in rows])
    return SuccessResponse({"total": total, "items": [{
        "id": row.Ledger.id,
        "created_at": iso(row.Ledger.created_at),
        "warehouse_id": row.Ledger.warehouse_id, "warehouse_name": row.warehouse_name,
        "goods_id": row.Ledger.goods_id, "goods_code": row.goods_code, "goods_name": row.goods_name,
        "goods_spec": row.goods_spec, "unit_name": row.unit_name,
        "quantity": quantity_text(row.Ledger.quantity), "balance_after": quantity_text(row.Ledger.balance_after),
        "source_type": row.Ledger.source_type,
        "source_label": SOURCE_LABELS.get(row.Ledger.source_type, row.Ledger.source_type),
        "source_id": row.Ledger.source_id, "source_no": row.Ledger.source_no,
        "operator": operators.get(row.Ledger.operator_id),
    } for row in rows]})


# ---------------------------------------------------------------- 期初库存单

class OpeningLineInput(BaseModel):
    goods_id: int = Field(gt=0)
    quantity: Quantity


class OpeningInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    warehouse_id: int = Field(gt=0)
    cutover_date: date
    source: str = Field(min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=1000)
    lines: list[OpeningLineInput] = Field(min_length=1, max_length=500)


opening_query = AuthPermission(["inventory:opening:query"])
opening_manage = AuthPermission(["inventory:opening:manage"])
opening_confirm = AuthPermission(["inventory:opening:confirm"])


async def _opening_detail(auth: Auth, opening: Opening) -> dict:
    lines = await auth.session.scalars(
        select(OpeningLine).where(OpeningLine.opening_id == opening.id).order_by(OpeningLine.line_no)
    )
    users = await user_names(auth.session, [opening.creator_id, opening.confirmed_by])
    warehouses = await names_by_id(auth.session, Warehouse, [opening.warehouse_id])
    return {
        **_opening_summary(opening, users, warehouses),
        "description": opening.description,
        "lines": [{
            "id": line.id, "line_no": line.line_no, "goods_id": line.goods_id, "goods_code": line.goods_code,
            "goods_name": line.goods_name, "goods_spec": line.goods_spec, "unit_name": line.unit_name,
            "quantity": quantity_text(line.quantity),
        } for line in lines],
    }


def _opening_summary(opening: Opening, users: dict, warehouses: dict) -> dict:
    return {
        "id": opening.id, "no": opening.no, "warehouse_id": opening.warehouse_id,
        "warehouse_name": warehouses.get(opening.warehouse_id), "cutover_date": opening.cutover_date.isoformat(),
        "source": opening.source, "status": opening.status, "status_label": STATUS_LABELS[opening.status],
        "creator": users.get(opening.creator_id), "created_at": iso(opening.created_at),
        "confirmed_by": users.get(opening.confirmed_by), "confirmed_at": iso(opening.confirmed_at),
    }


async def _write_opening_lines(auth: Auth, opening: Opening, data: OpeningInput) -> None:
    goods_ids = [line.goods_id for line in data.lines]
    if len(goods_ids) != len(set(goods_ids)):
        raise bad_request("同一商品请合并为一行")
    goods = await load_goods(auth.session, goods_ids)
    await auth.session.execute(delete(OpeningLine).where(OpeningLine.opening_id == opening.id))
    for number, line in enumerate(data.lines, start=1):
        item = goods[line.goods_id]
        auth.session.add(OpeningLine(
            opening_id=opening.id, line_no=number, goods_id=item["id"], goods_code=item["code"],
            goods_name=item["name"], goods_spec=item["spec"], unit_id=item["unit_id"], unit_name=item["unit_name"],
            quantity=line.quantity,
        ))
    await auth.session.flush()


async def _lock_opening(auth: Auth, opening_id: int) -> Opening:
    opening = await auth.session.get(Opening, opening_id, with_for_update=True, populate_existing=True)
    if opening is None:
        raise not_found("期初库存单不存在")
    return opening


@router.get("/openings", summary="期初库存单列表")
async def list_openings(
    status: Optional[str] = None, keyword: str = "", auth: Auth = Depends(opening_query),
) -> SuccessResponse:
    statement = select(Opening)
    if status:
        statement = statement.where(Opening.status == status)
    if keyword.strip():
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(or_(Opening.no.ilike(pattern), Opening.source.ilike(pattern)))
    openings = list(await auth.session.scalars(statement.order_by(Opening.id.desc())))
    users = await user_names(auth.session, [user for item in openings for user in (item.creator_id, item.confirmed_by)])
    warehouses = await names_by_id(auth.session, Warehouse, [item.warehouse_id for item in openings])
    return SuccessResponse([_opening_summary(item, users, warehouses) for item in openings])


@router.get("/openings/{opening_id}", summary="期初库存单详情")
async def get_opening(opening_id: int, auth: Auth = Depends(opening_query)) -> SuccessResponse:
    opening = await auth.session.get(Opening, opening_id)
    if opening is None:
        raise not_found("期初库存单不存在")
    return SuccessResponse(await _opening_detail(auth, opening))


@router.post("/openings", summary="新建期初库存单")
async def create_opening(data: OpeningInput, auth: Auth = Depends(opening_manage)) -> SuccessResponse:
    await require_warehouse(auth.session, data.warehouse_id)
    opening = Opening(
        no=await next_number(auth.session, "QC", today_period()), warehouse_id=data.warehouse_id,
        cutover_date=data.cutover_date, source=data.source, description=data.description or None,
        status=DRAFT, creator_id=auth.user.id,
    )
    auth.session.add(opening)
    await auth.session.flush()
    await _write_opening_lines(auth, opening, data)
    return SuccessResponse(await _opening_detail(auth, opening), msg="已保存草稿")


@router.put("/openings/{opening_id}", summary="修改期初库存单草稿")
async def update_opening(opening_id: int, data: OpeningInput, auth: Auth = Depends(opening_manage)) -> SuccessResponse:
    opening = await _lock_opening(auth, opening_id)
    if opening.status != DRAFT:
        raise conflict("只有草稿可以修改")
    await require_warehouse(auth.session, data.warehouse_id)
    opening.warehouse_id = data.warehouse_id
    opening.cutover_date = data.cutover_date
    opening.source = data.source
    opening.description = data.description or None
    await _write_opening_lines(auth, opening, data)
    return SuccessResponse(await _opening_detail(auth, opening), msg="已保存草稿")


@router.delete("/openings/{opening_id}", summary="删除期初库存单草稿")
async def delete_opening(opening_id: int, auth: Auth = Depends(opening_manage)) -> SuccessResponse:
    opening = await _lock_opening(auth, opening_id)
    if opening.status != DRAFT:
        raise conflict("已确认的期初库存单不能删除")
    await auth.session.delete(opening)
    return SuccessResponse(msg="删除成功")


@router.post("/openings/{opening_id}/confirm", summary="确认期初库存单")
async def confirm_opening(opening_id: int, auth: Auth = Depends(opening_confirm)) -> SuccessResponse:
    opening = await _lock_opening(auth, opening_id)
    if opening.status == CONFIRMED:
        return SuccessResponse(await _opening_detail(auth, opening), msg="该单据已确认")
    warehouse = await require_warehouse(auth.session, opening.warehouse_id)
    lines = list(await auth.session.scalars(
        select(OpeningLine).where(OpeningLine.opening_id == opening.id).order_by(OpeningLine.line_no)
    ))
    if not lines:
        raise bad_request("期初库存单没有商品行")
    goods = await load_goods(auth.session, [line.goods_id for line in lines])
    changed = [line.goods_name for line in lines if goods[line.goods_id]["unit_id"] != line.unit_id]
    if changed:
        raise conflict(f"商品单位已变更，请重新保存草稿：{'、'.join(changed)}")

    taken = []
    for line in lines:
        inserted = await auth.session.scalar(insert(OpeningMark).values(
            warehouse_id=opening.warehouse_id, goods_id=line.goods_id, opening_id=opening.id,
        ).on_conflict_do_nothing().returning(OpeningMark.goods_id))
        if inserted is None:
            taken.append(line.goods_name)
    if taken:
        raise conflict(f"{warehouse.name} 已结转过以下商品的期初库存，不能重复登记：{'、'.join(taken)}")

    await apply_movements(auth.session, [Movement(
        warehouse_id=opening.warehouse_id, goods_id=line.goods_id, quantity=line.quantity,
        source_type="opening", source_id=opening.id, source_no=opening.no, source_line_id=line.id,
    ) for line in lines], operator_id=auth.user.id)
    opening.status = CONFIRMED
    opening.confirmed_by = auth.user.id
    opening.confirmed_at = datetime.now(timezone.utc)
    await auth.session.flush()
    return SuccessResponse(await _opening_detail(auth, opening), msg="已确认，库存已更新")
