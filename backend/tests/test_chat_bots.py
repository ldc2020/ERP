"""群机器人：入站推送、加签、限频、去重，被 @ 后外呼与回复，以及外呼地址防护。"""

import json
import socket
import time
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import insert

from app.core import outbound
from app.core.outbound import OutboundError, validate_public_url
from app.models.system import UserModel
from app.modules.chat import bots
from tests.test_chat import POSTGRES_URL, ChatHarness


@skipUnless(POSTGRES_URL, "Set CHAT_TEST_POSTGRES_URL to run disposable PostgreSQL integration tests")
class ChatBotTest(ChatHarness):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        async with self.sessions.begin() as session:
            await session.execute(insert(UserModel), [
                {"id": 5, "username": "carol", "name": "Carol", "password": "private-hash", "available": True,
                 "is_superuser": False, "dept_id": 1},
            ])
        self.calls = []
        self.reply = (200, b'{"msgtype": "text", "text": {"content": "SP0001 \xe7\xbb\x93\xe5\xad\x98 7.250 \xe5\x90\xa8"}}')
        self.patches = [
            patch.object(bots, "session_factory", self.sessions),
            patch.object(bots, "post", self.fake_post),
            patch.object(bots, "validate_public_url", lambda url, allow_private=False: None),
        ]
        for item in self.patches:
            item.start()

    async def asyncTearDown(self):
        for item in self.patches:
            item.stop()
        await super().asyncTearDown()

    async def fake_post(self, url, body, headers, **kwargs):
        self.calls.append((url, json.loads(body), headers, body))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    async def ok(self, method, path, user="alice", body=None):
        status, payload = await self.request(method, path, user, body)
        self.assertEqual((status, payload["code"]), (200, 200), payload)
        return payload["data"]

    async def hook(self, path, body, query=""):
        return await self.request("POST", f"{path}{query}", None, body)

    async def setup_group(self, outgoing=False, user="admin"):
        group = await self.ok("POST", "/api/chat/groups", user, {"user_ids": [1, 2], "client_id": str(uuid4())})
        bot = await self.ok("POST", f"/api/chat/groups/{group['id']}/bots", user, {
            "name": "库存助手", "description": "查库存",
            **({"outgoing_url": "https://bot.example.com/erp", "outgoing_enabled": True} if outgoing else {}),
        })
        return group, bot

    async def history(self, conversation, user="alice"):
        return (await self.ok("GET", f"/api/chat/conversations/{conversation}/messages", user))["items"]

    async def test_inbound_push_posts_into_the_group_with_mentions_and_dedupe(self):
        group, bot = await self.setup_group()
        self.assertTrue(bot["webhook_path"].startswith("/api/chat/hooks/"))
        self.assertEqual(len(bot["secret"]), 48)
        status, payload = await self.hook(bot["webhook_path"], {
            "msgtype": "text", "text": {"content": "库存预警：SP0001 低于 10 吨"},
            "at": {"usernames": ["bob", "carol"]}, "msg_id": "alert-1",
        })
        self.assertEqual((status, payload["code"]), (200, 200), payload)
        again = await self.hook(bot["webhook_path"], {"msgtype": "text", "text": {"content": "重复"}, "msg_id": "alert-1"})
        self.assertEqual(again[1]["data"], {"message_id": payload["data"]["message_id"], "duplicate": True})
        await self.hook(bot["webhook_path"], {"msgtype": "markdown", "markdown": {"title": "日报", "text": "## 今日入库\n- 螺纹钢"}})

        messages = [item for item in await self.history(group["id"]) if item["sender_type"] == "bot"]
        self.assertEqual([(item["kind"], item["sender"]["name"]) for item in messages],
                         [("text", "库存助手"), ("markdown", "库存助手")])
        # carol 不在群里，只 @ 到 bob。
        self.assertEqual(messages[0]["mentions"], [{"type": "user", "id": 2}])
        listing = {item["id"]: item for item in await self.ok("GET", "/api/chat/conversations", "bob")}
        self.assertTrue(listing[group["id"]]["mentioned_me"])

    async def test_inbound_rejects_bad_tokens_payloads_signatures_and_floods(self):
        group, bot = await self.setup_group()
        status, payload = await self.hook("/api/chat/hooks/not-a-real-token-value", {"msgtype": "text", "text": {"content": "x"}})
        self.assertEqual(payload["code"], 404)
        for body in ({"msgtype": "image"}, {"msgtype": "text"}, {"msgtype": "text", "text": {"content": "  "}},
                     {"msgtype": "text", "text": {"content": "长" * 4001}}):
            self.assertEqual((await self.hook(bot["webhook_path"], body))[1]["code"], 400, body)

        signed = await self.ok("PATCH", f"/api/chat/bots/{bot['id']}", "admin", {"sign_required": True})
        self.assertTrue(signed["sign_required"])
        body = {"msgtype": "text", "text": {"content": "已加签"}}
        self.assertEqual((await self.hook(bot["webhook_path"], body))[1]["code"], 403)
        now = str(int(time.time() * 1000))
        self.assertEqual((await self.hook(bot["webhook_path"], body, f"?timestamp={now}&sign=wrong"))[1]["code"], 403)
        old = str(int(time.time() * 1000) - 10 * 60 * 1000)
        old_sign = bots.inbound_sign(bot["secret"], old)
        self.assertEqual((await self.hook(bot["webhook_path"], body, f"?timestamp={old}&sign={old_sign}"))[1]["code"], 403)
        from urllib.parse import quote
        good = quote(bots.inbound_sign(bot["secret"], now), safe="")
        self.assertEqual((await self.hook(bot["webhook_path"], body, f"?timestamp={now}&sign={good}"))[1]["code"], 200)

        reset = await self.ok("POST", f"/api/chat/bots/{bot['id']}/reset", "admin")
        self.assertEqual((await self.hook(bot["webhook_path"], body))[1]["code"], 404)
        await self.ok("PATCH", f"/api/chat/bots/{bot['id']}", "admin", {"sign_required": False})
        codes = [(await self.hook(reset["webhook_path"], {"msgtype": "text", "text": {"content": f"第{i}条"}}))[1]["code"]
                 for i in range(bots.INBOUND_PER_MINUTE + 1)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(codes.count(200), bots.INBOUND_PER_MINUTE - 1)  # 前面已有一条加签消息

        await self.ok("DELETE", f"/api/chat/groups/{group['id']}", "admin")
        self.assertEqual((await self.hook(reset["webhook_path"], body))[1]["code"], 410)

    async def test_only_owner_manages_bots_and_outgoing_needs_permission(self):
        group = await self.ok("POST", "/api/chat/groups", "alice", {"user_ids": [2], "client_id": str(uuid4())})
        status, payload = await self.request("POST", f"/api/chat/groups/{group['id']}/bots", "bob", {"name": "x"})
        self.assertEqual(payload["code"], 403)
        status, payload = await self.request("POST", f"/api/chat/groups/{group['id']}/bots", "alice", {
            "name": "外呼", "outgoing_url": "https://bot.example.com", "outgoing_enabled": True,
        })
        self.assertEqual(payload["code"], 403)
        self.assertIn("配置机器人外呼", payload["message"])
        bot = await self.ok("POST", f"/api/chat/groups/{group['id']}/bots", "alice", {"name": "推送"})
        listing = await self.ok("GET", f"/api/chat/groups/{group['id']}/bots", "bob")
        self.assertEqual((listing["can_manage"], listing["can_configure_outgoing"]), (False, False))
        self.assertNotIn("outgoing_url", listing["items"][0])
        self.assertEqual((await self.request("GET", f"/api/chat/bots/{bot['id']}/calls", "bob"))[1]["code"], 403)
        await self.ok("DELETE", f"/api/chat/bots/{bot['id']}", "alice")
        self.assertEqual((await self.hook(bot["webhook_path"], {"msgtype": "text", "text": {"content": "x"}}))[1]["code"], 404)

    async def test_mention_calls_outgoing_service_and_posts_the_reply(self):
        group, bot = await self.setup_group(outgoing=True)
        history = await self.history(group["id"])
        self.assertIn("@它的消息会发送到外部服务", history[-1]["content"])
        message = await self.ok("POST", f"/api/chat/conversations/{group['id']}/messages", "alice", {
            "content": "@库存助手 查一下 SP0001", "client_id": str(uuid4()),
            "mentions": [{"type": "bot", "id": bot["id"]}],
        })
        self.assertEqual(len(self.calls), 1)
        url, payload, headers, body = self.calls[0]
        self.assertEqual(url, "https://bot.example.com/erp")
        self.assertEqual(payload["message"]["id"], message["id"])
        self.assertEqual(payload["sender"]["username"], "alice")
        self.assertEqual(headers["X-ERP-Signature"], bots.outgoing_sign(bot["secret"], headers["X-ERP-Timestamp"], body))
        reply = (await self.history(group["id"]))[-1]
        self.assertEqual((reply["sender_type"], reply["reply_to_id"], reply["content"]),
                         ("bot", message["id"], "SP0001 结存 7.250 吨"))
        calls = await self.ok("GET", f"/api/chat/bots/{bot['id']}/calls", "admin")
        self.assertEqual((calls[0]["status"], calls[0]["http_status"], calls[0]["reply_message_id"]),
                         ("success", 200, reply["id"]))

        # 未 @ 机器人的消息不外呼；外部失败时群里有提示，记录写明原因。
        await self.ok("POST", f"/api/chat/conversations/{group['id']}/messages", "alice",
                      {"content": "普通消息", "client_id": str(uuid4())})
        self.assertEqual(len(self.calls), 1)
        for reply, reason in ((OutboundError("请求超时"), "请求超时"), ((500, b"oops"), "外部接口返回状态 500"),
                              ((200, b"not json"), "回复格式不正确")):
            self.reply = reply
            await self.ok("POST", f"/api/chat/conversations/{group['id']}/messages", "bob", {
                "content": "@库存助手 再查", "client_id": str(uuid4()), "mentions": [{"type": "bot", "id": bot["id"]}],
            })
            last = (await self.history(group["id"]))[-1]
            self.assertEqual(last["content"], f"机器人暂时无法响应（{reason}）")
            self.assertEqual((await self.ok("GET", f"/api/chat/bots/{bot['id']}/calls", "admin"))[0]["error"], reason)
        self.reply = (204, b"")
        await self.ok("POST", f"/api/chat/conversations/{group['id']}/messages", "bob", {
            "content": "@库存助手 记一下", "client_id": str(uuid4()), "mentions": [{"type": "bot", "id": bot["id"]}],
        })
        self.assertEqual((await self.history(group["id"]))[-1]["content"], "@库存助手 记一下")

    async def test_interrupted_calls_are_marked_failed_on_startup(self):
        group, bot = await self.setup_group(outgoing=True)
        with patch.object(bots, "dispatch_calls", lambda ids: None), \
                patch("app.modules.chat.router.dispatch_calls", lambda ids: None):
            await self.ok("POST", f"/api/chat/conversations/{group['id']}/messages", "alice", {
                "content": "@库存助手", "client_id": str(uuid4()), "mentions": [{"type": "bot", "id": bot["id"]}],
            })
        self.assertEqual(await bots.fail_interrupted_calls(), 1)
        calls = await self.ok("GET", f"/api/chat/bots/{bot['id']}/calls", "admin")
        self.assertEqual((calls[0]["status"], calls[0]["error"]), ("failed", "服务重启，调用未完成"))


class OutboundGuardTest(TestCase):
    def resolve(self, *addresses):
        return patch.object(outbound.socket, "getaddrinfo", lambda *args, **kwargs: [
            (socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))
            for address in addresses
        ])

    def test_private_loopback_and_metadata_addresses_are_refused(self):
        for address in ("127.0.0.1", "169.254.0.23", "169.254.169.254", "10.0.0.8", "192.168.1.2", "172.17.0.1",
                        "::1", "::ffff:127.0.0.1", "0.0.0.0", "100.100.100.200"):
            with self.resolve(address), self.assertRaises(OutboundError, msg=address):
                validate_public_url("https://bot.example.com/hook")
        with self.resolve("93.184.216.34", "10.0.0.8"), self.assertRaises(OutboundError):
            validate_public_url("https://mixed.example.com/hook")
        with self.resolve("10.0.0.8"):
            validate_public_url("https://intranet.example.com/hook", allow_private=True)
        with self.resolve("127.0.0.1"), self.assertRaises(OutboundError):
            validate_public_url("https://localhost/hook", allow_private=True)
        with self.resolve("93.184.216.34"):
            validate_public_url("https://bot.example.com/hook")

    def test_only_plain_http_urls_without_credentials(self):
        for url in ("ftp://example.com", "file:///etc/passwd", "https://user:pass@example.com", "example.com"):
            with self.assertRaises(OutboundError, msg=url):
                validate_public_url(url)
