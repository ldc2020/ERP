import json
from unittest import IsolatedAsyncioTestCase
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.system import auth


class LoginConfigTest(IsolatedAsyncioTestCase):
    async def test_login_config_exposes_only_captcha_switch_and_company_name(self):
        for enabled, profile, name in ((False, None, None), (True, SimpleNamespace(name="白泥贸易"), "白泥贸易")):
            session = SimpleNamespace(get=AsyncMock(return_value=profile))
            with self.subTest(enabled=enabled), patch.object(auth.settings, "CAPTCHA_ENABLE", enabled):
                response = await auth.get_login_config(session)
                self.assertEqual(
                    json.loads(response.body)["data"], {"captcha_enabled": enabled, "company_name": name},
                )

    async def test_enabled_captcha_still_blocks_login_without_verification(self):
        from app.core.exceptions import CustomException
        from app.services.system.auth_service import LoginService
        from types import SimpleNamespace

        check = AsyncMock(side_effect=CustomException(msg="验证码不能为空"))
        with patch.object(auth.settings, "CAPTCHA_ENABLE", True), patch(
            "app.services.system.auth_service.CaptchaService.check_captcha", check
        ):
            with self.assertRaises(CustomException):
                await LoginService.authenticate_user(
                    SimpleNamespace(captcha_key="", captcha=""), None, None
                )
        check.assert_awaited_once()
