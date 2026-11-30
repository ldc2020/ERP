"""供单据模块读取基础资料并做启用校验。"""

from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.basedata.models import Goods, Partner, Unit, Warehouse
from app.modules.common import bad_request


async def load_goods(session: AsyncSession, goods_ids: Iterable[int], require_available: bool = True) -> dict[int, dict]:
    """返回商品快照（编号、品名、规格、单位），供单据行保存交易时的资料。"""

    ids = set(goods_ids)
    rows = await session.execute(
        select(Goods, Unit.name).join(Unit, Unit.id == Goods.unit_id).where(Goods.id.in_(ids))
    ) if ids else []
    found = {}
    for goods, unit_name in rows:
        found[goods.id] = {
            "id": goods.id, "code": goods.code, "name": goods.name, "spec": goods.spec,
            "unit_id": goods.unit_id, "unit_name": unit_name, "available": goods.available,
        }
    missing = ids - set(found)
    if missing:
        raise bad_request("商品不存在，请刷新后重新选择")
    if require_available:
        disabled = [item["name"] for item in found.values() if not item["available"]]
        if disabled:
            raise bad_request(f"商品已停用：{'、'.join(disabled)}")
    return found


async def require_warehouse(session: AsyncSession, warehouse_id: int, require_available: bool = True) -> Warehouse:
    warehouse = await session.get(Warehouse, warehouse_id)
    if warehouse is None:
        raise bad_request("仓库不存在")
    if require_available and not warehouse.available:
        raise bad_request(f"仓库 {warehouse.name} 已停用")
    return warehouse


async def require_partner(
    session: AsyncSession, partner_id: int, role: Optional[str] = None, require_available: bool = True,
) -> Partner:
    partner = await session.get(Partner, partner_id)
    if partner is None:
        raise bad_request("往来单位不存在")
    if require_available and not partner.available:
        raise bad_request(f"往来单位 {partner.name} 已停用")
    if role == "supplier" and not partner.is_supplier:
        raise bad_request(f"{partner.name} 不是供应商")
    if role == "customer" and not partner.is_customer:
        raise bad_request(f"{partner.name} 不是客户")
    return partner


async def names_by_id(session: AsyncSession, model, ids: Iterable[int]) -> dict[int, str]:
    ids = {value for value in ids if value is not None}
    if not ids:
        return {}
    return {row.id: row.name for row in await session.execute(select(model.id, model.name).where(model.id.in_(ids)))}
