from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from app.core.exceptions import CustomException
from app.core.security import decode_jwt_token
from app.services.system import device_session


class DeviceSessionTest(IsolatedAsyncioTestCase):
    async def test_logins_are_independent_and_have_fixed_ttl(self) -> None:
        redis = AsyncMock()
        first, secret = await device_session.remember(redis, 7, "staff")
        second, _ = await device_session.remember(redis, 7, "staff")
        self.assertNotEqual(first.refresh_token, second.refresh_token)
        redis.set.assert_any_await(first.refresh_token, "7", ex=180 * 86400)
        self.assertNotIn(secret, first.model_dump_json())
        sid = device_session.device_id(secret)
        near_expiry = device_session.tokens("staff", sid, 10)
        claims = decode_jwt_token(near_expiry.access_token)
        self.assertEqual(claims.sid, sid)
        self.assertLessEqual(int(claims.exp), datetime.now(timezone.utc).timestamp() + 10)

    async def test_marker_requires_matching_cookie(self) -> None:
        with self.assertRaises(CustomException) as error:
            await device_session.renew("device.other", "secret", AsyncMock(), AsyncMock())
        self.assertEqual(error.exception.status_code, 401)
