from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.modules.basedata.models import Partner
from app.modules.basedata.service import require_partner, require_warehouse
from app.modules.common import AnyPermission, conflict, has_permission
from app.modules.documents import CONFIRMED, DRAFT, REVERSED, STATUS_LABELS
from app.modules.inventory.service import Movement, apply_movements
from app.modules.purchase.models import Receipt, ReceiptLine
from app.modules.purchase.service import (
    CONFIRM, CREATE, PRICE, QUERY, REVERSE, ReceiptInput, confirm, create_draft, detail, lock, summaries, write_lines,
)
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


router = APIRouter(prefix="/receipts", route_class=OperationLogRoute, tags=["采购收货"])


class ReverseInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=200)


@router.get("", summary="采购收货单列表")
async def list_receipts(
    status: Optional[str] = None,
    keyword: str = "",
    partner_id: Optional[int] = None,
    warehouse_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    mine: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    auth: Auth = Depends(AuthPermission([QUERY])),
) -> SuccessResponse:
    conditions = []
    if status:
        conditions.append(Receipt.status == status)
    if keyword.strip():
        pattern = f"%{keyword.strip()}%"
        conditions.append(or_(Receipt.no.ilike(pattern), Receipt.partner_id.in_(
            select(Partner.id).where(Partner.name.ilike(pattern))
        )))
    if partner_id:
        conditions.append(Receipt.partner_id == partner_id)
    if warehouse_id:
        conditions.append(Receipt.warehouse_id == warehouse_id)
    if date_from:
        conditions.append(Receipt.business_date >= date_from)
    if date_to:
        conditions.append(Receipt.business_date <= date_to)
    if mine:
        conditions.append(Receipt.creator_id == auth.user.id)
    total = await auth.session.scalar(select(func.count()).select_from(Receipt).where(*conditions))
    receipts = list(await auth.session.scalars(
        select(Receipt).where(*conditions).order_by(Receipt.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ))
    return SuccessResponse({"total": total, "items": await summaries(auth, receipts), "show_price": has_permission(auth, PRICE)})


@router.get("/pending", summary="工作台待处理收货单")
async def pending_receipts(auth: Auth = Depends(AnyPermission([CREATE, CONFIRM]))) -> SuccessResponse:
    result = {}
    groups = []
    if has_permission(auth, CONFIRM):
        groups.append(("to_confirm", Receipt.status == DRAFT))
    if has_permission(auth, CREATE):
        groups.append(("my_drafts", (Receipt.status == DRAFT) & (Receipt.creator_id == auth.user.id)))
    for name, condition in groups:
        total = await auth.session.scalar(select(func.count()).select_from(Receipt).where(condition))
        receipts = list(await auth.session.scalars(
            select(Receipt).where(condition).order_by(Receipt.business_date, Receipt.id).limit(5)
        ))
        result[name] = {"total": total, "items": await summaries(auth, receipts)}
    return SuccessResponse(result)


@router.get("/{receipt_id}", summary="采购收货单详情")
async def get_receipt(receipt_id: int, auth: Auth = Depends(AuthPermission([QUERY]))) -> SuccessResponse:
    receipt = await auth.session.get(Receipt, receipt_id)
    if receipt is None:
        raise not_found("采购收货单不存在")
    return SuccessResponse(await detail(auth, receipt))


@router.post("", summary="新建采购收货单草稿")
async def create_receipt(data: ReceiptInput, auth: Auth = Depends(AuthPermission([CREATE]))) -> SuccessResponse:
    receipt = await create_draft(auth, data)
    return SuccessResponse(await detail(auth, receipt), msg="已保存草稿")


@router.put("/{receipt_id}", summary="修改采购收货单草稿")
async def update_receipt(receipt_id: int, data: ReceiptInput, auth: Auth = Depends(AuthPermission([CREATE]))) -> SuccessResponse:
    receipt = await lock(auth, receipt_id)
    if receipt.status != DRAFT:
        raise conflict("只有草稿可以修改，已确认的单据请冲销后重新录入")
    await require_partner(auth.session, data.partner_id, "supplier")
    await require_warehouse(auth.session, data.warehouse_id)
    receipt.partner_id = data.partner_id
    receipt.warehouse_id = data.warehouse_id
    receipt.business_date = data.business_date
    receipt.description = data.description or None
    await write_lines(auth, receipt, data)
    return SuccessResponse(await detail(auth, receipt), msg="已保存草稿")


@router.delete("/{receipt_id}", summary="删除采购收货单草稿")
async def delete_receipt(receipt_id: int, auth: Auth = Depends(AuthPermission([CREATE]))) -> SuccessResponse:
    receipt = await lock(auth, receipt_id)
    if receipt.status != DRAFT:
        raise conflict("已确认的单据不能删除，请使用冲销")
    await auth.session.delete(receipt)
    return SuccessResponse(msg="删除成功")


@router.post("/{receipt_id}/confirm", summary="确认收货入库")
async def confirm_receipt(receipt_id: int, auth: Auth = Depends(AuthPermission([CONFIRM]))) -> SuccessResponse:
    receipt = await lock(auth, receipt_id)
    if not await confirm(auth, receipt):
        return SuccessResponse(await detail(auth, receipt), msg=f"该单据{STATUS_LABELS[receipt.status]}")
    return SuccessResponse(await detail(auth, receipt), msg="已确认收货，库存已更新")


@router.post("/{receipt_id}/reverse", summary="冲销采购收货单")
async def reverse_receipt(
    receipt_id: int, data: ReverseInput, auth: Auth = Depends(AuthPermission([REVERSE])),
) -> SuccessResponse:
    receipt = await lock(auth, receipt_id)
    if receipt.status == REVERSED:
        return SuccessResponse(await detail(auth, receipt), msg="该单据已冲销")
    if receipt.status != CONFIRMED:
        raise conflict("草稿不需要冲销，可以直接修改或删除")
    lines = list(await auth.session.scalars(
        select(ReceiptLine).where(ReceiptLine.receipt_id == receipt.id).order_by(ReceiptLine.line_no)
    ))
    await apply_movements(auth.session, [Movement(
        warehouse_id=receipt.warehouse_id, goods_id=line.goods_id, quantity=-line.quantity,
        source_type="purchase_receipt_reversal", source_id=receipt.id, source_no=receipt.no, source_line_id=line.id,
    ) for line in lines], operator_id=auth.user.id)
    receipt.status = REVERSED
    receipt.reversed_by = auth.user.id
    receipt.reversed_at = datetime.now(timezone.utc)
    receipt.reversal_reason = data.reason
    await auth.session.flush()
    return SuccessResponse(await detail(auth, receipt), msg="已冲销，库存已扣回")
