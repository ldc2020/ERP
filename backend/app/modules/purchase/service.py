"""采购收货单的建单、写行、确认与展示。收货单页面和智能进货共用这里的校验。"""

from collections import defaultdict, deque
from datetime import date, datetime, timezone
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select

from app.modules.basedata.models import Partner, Warehouse
from app.modules.basedata.service import load_goods, names_by_id, require_partner, require_warehouse
from app.modules.common import (
    bad_request, conflict, forbidden, has_permission, line_amount, money_text, next_number, not_found,
    price_text, quantity_text, today_period,
)
from app.modules.documents import CONFIRMED, DRAFT, STATUS_LABELS, Quantity, UnitPrice, iso, user_names
from app.modules.inventory.service import Movement, apply_movements
from app.modules.purchase.models import Receipt, ReceiptLine
from app.schemas.system import Auth


QUERY = "purchase:receipt:query"
CREATE = "purchase:receipt:create"
CONFIRM = "purchase:receipt:confirm"
REVERSE = "purchase:receipt:reverse"
PRICE = "purchase:receipt:price"


class LineInput(BaseModel):
    goods_id: int = Field(gt=0)
    quantity: Quantity
    unit_price: Optional[UnitPrice] = None


class ReceiptInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    partner_id: int = Field(gt=0)
    warehouse_id: int = Field(gt=0)
    business_date: date
    description: Optional[str] = Field(default=None, max_length=1000)
    lines: list[LineInput] = Field(min_length=1, max_length=500)


def _flags(auth: Auth, receipt: Receipt) -> dict:
    return {
        "can_edit": receipt.status == DRAFT and has_permission(auth, CREATE),
        "can_confirm": receipt.status == DRAFT and has_permission(auth, CONFIRM),
        "can_reverse": receipt.status == CONFIRMED and has_permission(auth, REVERSE),
    }


async def summaries(auth: Auth, receipts: list[Receipt]) -> list[dict]:
    show_price = has_permission(auth, PRICE)
    users = await user_names(auth.session, [
        user for item in receipts for user in (item.creator_id, item.confirmed_by, item.reversed_by)
    ])
    partners = await names_by_id(auth.session, Partner, [item.partner_id for item in receipts])
    warehouses = await names_by_id(auth.session, Warehouse, [item.warehouse_id for item in receipts])
    counts = dict((await auth.session.execute(
        select(ReceiptLine.receipt_id, func.count()).where(
            ReceiptLine.receipt_id.in_([item.id for item in receipts])
        ).group_by(ReceiptLine.receipt_id)
    )).all()) if receipts else {}
    return [{
        "id": item.id, "no": item.no, "partner_id": item.partner_id, "partner_name": partners.get(item.partner_id),
        "warehouse_id": item.warehouse_id, "warehouse_name": warehouses.get(item.warehouse_id),
        "business_date": item.business_date.isoformat(), "status": item.status,
        "status_label": STATUS_LABELS[item.status], "line_count": counts.get(item.id, 0),
        **({"total_amount": money_text(item.total_amount)} if show_price else {}),
        "creator": users.get(item.creator_id), "created_at": iso(item.created_at),
        "confirmed_by": users.get(item.confirmed_by), "confirmed_at": iso(item.confirmed_at),
        "reversed_by": users.get(item.reversed_by), "reversed_at": iso(item.reversed_at),
        "reversal_reason": item.reversal_reason,
    } for item in receipts]


async def detail(auth: Auth, receipt: Receipt) -> dict:
    show_price = has_permission(auth, PRICE)
    lines = await auth.session.scalars(
        select(ReceiptLine).where(ReceiptLine.receipt_id == receipt.id).order_by(ReceiptLine.line_no)
    )
    return {
        **(await summaries(auth, [receipt]))[0],
        **_flags(auth, receipt),
        "show_price": show_price,
        "description": receipt.description,
        "lines": [{
            "id": line.id, "line_no": line.line_no, "goods_id": line.goods_id, "goods_code": line.goods_code,
            "goods_name": line.goods_name, "goods_spec": line.goods_spec, "unit_name": line.unit_name,
            "quantity": quantity_text(line.quantity),
            **({"unit_price": price_text(line.unit_price), "amount": money_text(line.amount)} if show_price else {}),
        } for line in lines],
    }


async def lock(auth: Auth, receipt_id: int) -> Receipt:
    receipt = await auth.session.get(Receipt, receipt_id, with_for_update=True, populate_existing=True)
    if receipt is None:
        raise not_found("采购收货单不存在")
    return receipt


async def write_lines(auth: Auth, receipt: Receipt, data: ReceiptInput) -> None:
    show_price = has_permission(auth, PRICE)
    if not show_price and any(line.unit_price is not None for line in data.lines):
        raise forbidden("没有录入交易价格的权限")
    goods = await load_goods(auth.session, [line.goods_id for line in data.lines])

    # 没有价格权限的员工修改草稿时，沿用原单中同一商品已填写的单价。
    kept_prices: dict[int, deque] = defaultdict(deque)
    if not show_price:
        for line in await auth.session.scalars(
            select(ReceiptLine).where(ReceiptLine.receipt_id == receipt.id).order_by(ReceiptLine.line_no)
        ):
            kept_prices[line.goods_id].append(line.unit_price)

    await auth.session.execute(delete(ReceiptLine).where(ReceiptLine.receipt_id == receipt.id))
    amounts = []
    for number, line in enumerate(data.lines, start=1):
        item = goods[line.goods_id]
        price = line.unit_price if show_price else (
            kept_prices[line.goods_id].popleft() if kept_prices[line.goods_id] else None
        )
        amount = None if price is None else line_amount(line.quantity, price)
        amounts.append(amount)
        auth.session.add(ReceiptLine(
            receipt_id=receipt.id, line_no=number, goods_id=item["id"], goods_code=item["code"],
            goods_name=item["name"], goods_spec=item["spec"], unit_id=item["unit_id"], unit_name=item["unit_name"],
            quantity=line.quantity, unit_price=price, amount=amount,
        ))
    receipt.total_amount = None if any(amount is None for amount in amounts) else sum(amounts)
    await auth.session.flush()


async def create_draft(auth: Auth, data: ReceiptInput) -> Receipt:
    await require_partner(auth.session, data.partner_id, "supplier")
    await require_warehouse(auth.session, data.warehouse_id)
    receipt = Receipt(
        no=await next_number(auth.session, "CG", today_period()), partner_id=data.partner_id,
        warehouse_id=data.warehouse_id, business_date=data.business_date, description=data.description or None,
        status=DRAFT, creator_id=auth.user.id,
    )
    auth.session.add(receipt)
    await auth.session.flush()
    await write_lines(auth, receipt, data)
    return receipt


async def confirm(auth: Auth, receipt: Receipt) -> bool:
    """确认入库。单据已不是草稿时返回 False（重复确认只入库一次）。"""

    if receipt.status != DRAFT:
        return False
    await require_partner(auth.session, receipt.partner_id, "supplier")
    await require_warehouse(auth.session, receipt.warehouse_id)
    lines = list(await auth.session.scalars(
        select(ReceiptLine).where(ReceiptLine.receipt_id == receipt.id).order_by(ReceiptLine.line_no)
    ))
    if not lines:
        raise bad_request("收货单没有商品行")
    unpriced = [str(line.line_no) for line in lines if line.unit_price is None]
    if unpriced:
        raise bad_request(f"第 {'、'.join(unpriced)} 行未填写单价，请采购人员补全后再确认")
    goods = await load_goods(auth.session, [line.goods_id for line in lines])
    changed = [line.goods_name for line in lines if goods[line.goods_id]["unit_id"] != line.unit_id]
    if changed:
        raise conflict(f"商品单位已变更，请重新保存草稿：{'、'.join(changed)}")

    await apply_movements(auth.session, [Movement(
        warehouse_id=receipt.warehouse_id, goods_id=line.goods_id, quantity=line.quantity,
        source_type="purchase_receipt", source_id=receipt.id, source_no=receipt.no, source_line_id=line.id,
    ) for line in lines], operator_id=auth.user.id)
    receipt.status = CONFIRMED
    receipt.confirmed_by = auth.user.id
    receipt.confirmed_at = datetime.now(timezone.utc)
    await auth.session.flush()
    return True
