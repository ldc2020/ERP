"""单据模块共用的字段类型与经办人查询。"""

from decimal import Decimal
from typing import Annotated, Iterable

from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import UserModel


Quantity = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=3)]
UnitPrice = Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=4)]

DRAFT = "draft"
CONFIRMED = "confirmed"
REVERSED = "reversed"
STATUS_LABELS = {DRAFT: "草稿", CONFIRMED: "已确认", REVERSED: "已冲销"}


async def user_names(session: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    ids = {value for value in ids if value is not None}
    if not ids:
        return {}
    rows = await session.execute(select(
        UserModel.id, func.coalesce(func.nullif(UserModel.name, ""), UserModel.username),
    ).where(UserModel.id.in_(ids)))
    return {row[0]: row[1] for row in rows}


def iso(value):
    return value.isoformat() if value else None
