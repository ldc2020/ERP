"""库存记账。所有改变库存的单据都通过 apply_movements 在同一事务内写结存和流水。"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Sequence

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.basedata.models import Goods, Warehouse
from app.modules.common import conflict, quantity_text
from app.modules.inventory.models import Balance, Ledger


SOURCE_LABELS = {
    "opening": "期初库存",
    "purchase_receipt": "采购收货",
    "purchase_receipt_reversal": "采购收货冲销",
}


@dataclass(frozen=True)
class Movement:
    warehouse_id: int
    goods_id: int
    quantity: Decimal  # 入库为正，出库为负
    source_type: str
    source_id: int
    source_no: str
    source_line_id: Optional[int] = None


async def apply_movements(session: AsyncSession, movements: Sequence[Movement], operator_id: Optional[int]) -> None:
    """按仓库和商品合计后加锁核对结存，任一商品不足则整张单据不落账。"""

    totals: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for movement in movements:
        if movement.quantity == 0:
            raise ValueError("库存变动数量不能为 0")
        totals[(movement.warehouse_id, movement.goods_id)] += movement.quantity

    current: dict[tuple[int, int], Decimal] = {}
    shortages = []
    # 固定加锁顺序，避免两张单据交叉等待。
    for key in sorted(totals):
        warehouse_id, goods_id = key
        await session.execute(insert(Balance).values(
            warehouse_id=warehouse_id, goods_id=goods_id, quantity=0,
        ).on_conflict_do_nothing(index_elements=[Balance.warehouse_id, Balance.goods_id]))
        quantity = await session.scalar(select(Balance.quantity).where(
            Balance.warehouse_id == warehouse_id, Balance.goods_id == goods_id,
        ).with_for_update())
        current[key] = quantity
        if quantity + totals[key] < 0:
            shortages.append((key, quantity, -totals[key]))

    if shortages:
        raise await _shortage_error(session, shortages)

    for key in sorted(totals):
        if totals[key] == 0:
            continue
        await session.execute(update(Balance).where(
            Balance.warehouse_id == key[0], Balance.goods_id == key[1],
        ).values(quantity=current[key] + totals[key]))

    running = dict(current)
    for movement in movements:
        key = (movement.warehouse_id, movement.goods_id)
        running[key] += movement.quantity
        session.add(Ledger(
            warehouse_id=movement.warehouse_id, goods_id=movement.goods_id, quantity=movement.quantity,
            balance_after=running[key], source_type=movement.source_type, source_id=movement.source_id,
            source_no=movement.source_no, source_line_id=movement.source_line_id, operator_id=operator_id,
        ))
    await session.flush()


async def _shortage_error(session: AsyncSession, shortages) -> Exception:
    goods = {
        row.id: row.name for row in await session.execute(
            select(Goods.id, Goods.name).where(Goods.id.in_({key[1] for key, _, _ in shortages}))
        )
    }
    warehouses = {
        row.id: row.name for row in await session.execute(
            select(Warehouse.id, Warehouse.name).where(Warehouse.id.in_({key[0] for key, _, _ in shortages}))
        )
    }
    details = "；".join(
        f"{warehouses.get(key[0], key[0])} 的 {goods.get(key[1], key[1])} 现有 {quantity_text(have)}，"
        f"需要 {quantity_text(need)}"
        for key, have, need in shortages
    )
    return conflict(f"库存不足，本次操作未生效：{details}")
