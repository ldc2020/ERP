"""业务模块共用的权限判断、数量金额格式与单号生成。"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from fastapi import Depends, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.core.exceptions import CustomException
from app.schemas.system import Auth


QUANTITY = Decimal("0.001")
PRICE = Decimal("0.0001")
CENT = Decimal("0.01")


def permissions_of(auth: Auth) -> set[str]:
    return {
        menu.permission
        for role in auth.user.roles
        for menu in role.menus
        if menu.available and menu.permission
    }


def has_permission(auth: Auth, permission: str) -> bool:
    return bool(auth.user.is_superuser) or permission in permissions_of(auth)


def forbidden(message: str = "无权限操作") -> CustomException:
    return CustomException(msg=message, code=status.HTTP_403_FORBIDDEN, status_code=status.HTTP_403_FORBIDDEN)


def not_found(message: str) -> CustomException:
    return CustomException(msg=message, code=status.HTTP_404_NOT_FOUND, status_code=status.HTTP_404_NOT_FOUND)


def bad_request(message: str) -> CustomException:
    return CustomException(msg=message, code=status.HTTP_400_BAD_REQUEST, status_code=status.HTTP_400_BAD_REQUEST)


def conflict(message: str) -> CustomException:
    return CustomException(msg=message, code=status.HTTP_409_CONFLICT, status_code=status.HTTP_409_CONFLICT)


class AnyPermission:
    """拥有任一权限即可访问，用于多个岗位共用的下拉选项等只读接口。"""

    def __init__(self, permissions: Iterable[str]) -> None:
        self.permissions = set(permissions)

    async def __call__(self, auth: Auth = Depends(get_current_user)) -> Auth:
        if auth.user.is_superuser or self.permissions & permissions_of(auth):
            return auth
        raise forbidden()


def quantity_text(value: Optional[Decimal]) -> Optional[str]:
    return None if value is None else str(Decimal(value).quantize(QUANTITY))


def price_text(value: Optional[Decimal]) -> Optional[str]:
    return None if value is None else str(Decimal(value).quantize(PRICE))


def money_text(value: Optional[Decimal]) -> Optional[str]:
    return None if value is None else str(Decimal(value).quantize(CENT))


def line_amount(quantity: Decimal, unit_price: Decimal) -> Decimal:
    return (Decimal(quantity) * Decimal(unit_price)).quantize(CENT, rounding=ROUND_HALF_UP)


async def next_number(session: AsyncSession, prefix: str, period: str = "", width: int = 4) -> str:
    """在本实例内按前缀和期间递增编号，例如 CG20261130-0001、SP0001。"""

    last = await session.scalar(text(
        "INSERT INTO trade_number_sequence (prefix, period, last_value) VALUES (:prefix, :period, 1) "
        "ON CONFLICT (prefix, period) DO UPDATE SET last_value = trade_number_sequence.last_value + 1 "
        "RETURNING last_value"
    ), {"prefix": prefix, "period": period})
    separator = "-" if period else ""
    return f"{prefix}{period}{separator}{last:0{width}d}"


def today_period(day: Optional[date] = None) -> str:
    return (day or date.today()).strftime("%Y%m%d")
