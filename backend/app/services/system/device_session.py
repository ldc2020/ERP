"""Remember one browser installation without extending its original sign-in deadline."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import secrets

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import CustomException
from app.core.security import create_jwt_token
from app.crud.system import UserCRUD
from app.schemas.system import Auth, JWTPayload, JWTOut


COOKIE = "erp_device"
COOKIE_PATH = "/api/system/auth"
LIFETIME = 180 * 24 * 60 * 60
PREFIX = "device."


def device_id(secret: str) -> str:
    return sha256(secret.encode()).hexdigest()


def expired() -> CustomException:
    return CustomException(msg="设备登录已失效，请重新验证", code=401, status_code=401)


def tokens(username: str, sid: str, ttl: int) -> JWTOut:
    seconds = min(ttl, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    access = create_jwt_token(JWTPayload(
        sub=username, is_refresh=False, sid=sid,
        exp=datetime.now(timezone.utc) + timedelta(seconds=seconds),
    ))
    return JWTOut(access_token=access, refresh_token=PREFIX + sid, expires_in=seconds)


async def remember(redis: Redis, user_id: int, username: str) -> tuple[JWTOut, str]:
    secret = secrets.token_urlsafe(32)
    sid = device_id(secret)
    await redis.set(PREFIX + sid, str(user_id), ex=LIFETIME)
    return tokens(username, sid, LIFETIME), secret


async def renew(marker: str, secret: str, redis: Redis, session: AsyncSession) -> JWTOut:
    sid = device_id(secret)
    if marker != PREFIX + sid:
        raise expired()
    async with redis.pipeline(transaction=True) as pipe:
        user_id, ttl = await pipe.get(marker).ttl(marker).execute()
    if not user_id or ttl <= 0:
        raise expired()
    user = await UserCRUD(Auth(session=session)).get_by_id(int(user_id))
    if not user or not user.available:
        raise expired()
    return tokens(user.username, sid, ttl)
