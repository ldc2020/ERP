"""新消息推送（Web Push）的真实 API / PostgreSQL 回归：订阅校验、合并推送、未读角标与失效清理。

推送服务的 HTTP 请求被替换为本地记录，测试按 RFC 8291 用设备私钥解密请求体核对通知内容。
"""

import asyncio
import base64
import json
import os
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import func, insert, select, update

from app.core.outbound import OutboundError
from app.models.system import UserModel
from app.modules.chat import push
from app.modules.chat.models import ChatPushSubscription
from tests.test_chat import POSTGRES_URL, ChatHarness


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Device:
    """模拟一台开启了通知的 iPhone：持有订阅私钥，能解开推给它的通知。"""

    def __init__(self, host="web.push.apple.com"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.point = self.key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        self.secret = os.urandom(16)
        self.endpoint = f"https://{host}/{uuid4().hex}"

    def subscription(self):
        return {"endpoint": self.endpoint, "keys": {"p256dh": _b64(self.point), "auth": _b64(self.secret)}}

    def decrypt(self, body: bytes) -> dict:
        salt, size, key_length = body[:16], int.from_bytes(body[16:20], "big"), body[20]
        sender_point = body[21:21 + key_length]
        self_check = size == 4096 and key_length == 65
        sender = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender_point)
        shared = self.key.exchange(ec.ECDH(), sender)
        ikm = HKDF(hashes.SHA256(), 32, self.secret, b"WebPush: info\x00" + self.point + sender_point).derive(shared)
        cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
        plain = AESGCM(cek).decrypt(nonce, body[21 + key_length:], None)
        assert self_check and plain.endswith(b"\x02"), "unexpected record framing"
        return json.loads(plain[:-1])


@skipUnless(POSTGRES_URL, "Set CHAT_TEST_POSTGRES_URL to run disposable PostgreSQL integration tests")
class ChatPushTest(ChatHarness):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        async with self.sessions.begin() as session:
            await session.execute(insert(UserModel), [
                {"id": 5, "username": "carol", "name": "Carol", "password": "private-hash", "available": True,
                 "is_superuser": False, "dept_id": 1},
            ])
        self.sent = []
        self.responses = {}
        self.devices = {}
        self.patches = [
            patch.object(push, "session_factory", self.sessions),
            patch.object(push, "post", self.fake_post),
            patch.object(push.settings, "CHAT_PUSH_DELAY", 0.2),
        ]
        for item in self.patches:
            item.start()
        push.scheduler.start()

    async def asyncTearDown(self):
        await push.scheduler.stop()
        for item in self.patches:
            item.stop()
        await super().asyncTearDown()

    async def fake_post(self, url, body, headers, **kwargs):
        response = self.responses.get(url, (201, b""))
        if isinstance(response, Exception):
            raise response
        device = next(item for item in self.devices.values() if item.endpoint == url)
        self.sent.append({"url": url, "headers": headers, "payload": device.decrypt(body)})
        return response

    async def ok(self, method, path, user="alice", body=None, headers=None):
        status, payload = await self.request(method, path, user, body, headers)
        self.assertEqual((status, payload["code"]), (200, 200), payload)
        return payload["data"]

    async def subscribe(self, user, name=None, **kwargs):
        device = Device(**kwargs)
        self.devices[name or user] = device
        await self.ok("POST", "/api/chat/push/subscriptions", user, device.subscription(),
                      {"Origin": "https://erp.example.com", "User-Agent": "iPhone Safari"})
        return device

    async def say(self, conversation, content, user="alice", mentions=()):
        return await self.ok("POST", f"/api/chat/conversations/{conversation}/messages", user, {
            "content": content, "client_id": str(uuid4()), "mentions": list(mentions),
        })

    async def unread(self, user, conversation=None):
        if conversation is None:
            return (await self.ok("GET", "/api/chat/unread", user))["total"]
        listing = await self.ok("GET", "/api/chat/conversations", user)
        return next(item["unread_count"] for item in listing if item["id"] == conversation)

    def to(self, name):
        return [item["payload"] for item in self.sent if item["url"] == self.devices[name].endpoint]

    async def settle(self):
        await asyncio.sleep(push.settings.CHAT_PUSH_DELAY + 0.3)
        await asyncio.gather(*list(push.scheduler._tasks), return_exceptions=True)

    async def rows(self):
        async with self.sessions() as session:
            return list((await session.scalars(select(ChatPushSubscription).order_by(ChatPushSubscription.id))).all())

    # ------------------------------------------------------------------ 订阅

    async def test_config_requires_login_and_returns_the_instance_key(self):
        status, _ = await self.request("GET", "/api/chat/push/config", None)
        self.assertEqual(status, 401)
        data = await self.ok("GET", "/api/chat/push/config")
        self.assertEqual(data["public_key"], push.public_key())
        self.assertEqual(len(base64.urlsafe_b64decode(data["public_key"] + "=")), 65)

    async def test_subscription_accepts_only_browser_push_services_and_valid_keys(self):
        device = Device()
        for endpoint in (
            "http://web.push.apple.com/abc", "https://127.0.0.1/abcdefghijklmnop",
            "https://web.push.apple.com.evil.example/abc", "https://web.push.apple.com:8443/abc",
            "https://user:pw@web.push.apple.com/abc", "https://example.com/web.push.apple.com/abc",
        ):
            status, payload = await self.request("POST", "/api/chat/push/subscriptions", "alice", {
                **device.subscription(), "endpoint": endpoint,
            })
            self.assertEqual(payload["code"], 400, endpoint)
        bad_point = _b64(b"\x04" + os.urandom(64))
        status, payload = await self.request("POST", "/api/chat/push/subscriptions", "alice", {
            "endpoint": device.endpoint, "keys": {"p256dh": bad_point, "auth": _b64(device.secret)},
        })
        self.assertEqual(payload["code"], 400)
        self.assertEqual(await self.rows(), [])
        for host in ("web.push.apple.com", "fcm.googleapis.com", "updates.push.services.mozilla.com",
                     "wns2-sg2p.notify.windows.com"):
            await self.subscribe("alice", host, host=host)
        rows = await self.rows()
        self.assertEqual(len(rows), 4)
        self.assertEqual({row.subject for row in rows}, {"https://erp.example.com"})
        self.assertEqual(rows[0].user_agent, "iPhone Safari")

    async def test_same_device_moves_to_the_new_account_and_unsubscribe_is_per_owner(self):
        device = await self.subscribe("alice")
        await self.ok("POST", "/api/chat/push/subscriptions", "bob", device.subscription())
        rows = await self.rows()
        self.assertEqual([(row.user_id, row.endpoint) for row in rows], [(2, device.endpoint)])
        await self.ok("POST", "/api/chat/push/unsubscribe", "alice", {"endpoint": device.endpoint})
        self.assertEqual(len(await self.rows()), 1)
        await self.ok("POST", "/api/chat/push/unsubscribe", "bob", {"endpoint": device.endpoint})
        self.assertEqual(await self.rows(), [])

    async def test_each_account_keeps_its_ten_most_recent_devices(self):
        for index in range(12):
            await self.subscribe("alice", f"phone{index}")
        rows = await self.rows()
        self.assertEqual(len(rows), push.SUBSCRIPTIONS_PER_USER)
        self.assertNotIn(self.devices["phone0"].endpoint, {row.endpoint for row in rows})
        self.assertIn(self.devices["phone11"].endpoint, {row.endpoint for row in rows})

    # ------------------------------------------------------------------ 推送

    async def test_direct_messages_are_merged_into_one_notification_with_badge(self):
        conversation = (await self.ok("POST", "/api/chat/direct", "alice", {"user_id": 2}))["id"]
        await self.subscribe("bob")
        await self.subscribe("alice")
        await self.say(conversation, "第一条")
        await self.say(conversation, "  第二条\n 换行  ")
        await self.settle()
        self.assertEqual(self.to("alice"), [])
        self.assertEqual(self.to("bob"), [{
            "title": "Alice", "body": "[2条]第二条 换行", "tag": f"chat-{conversation}",
            "url": f"/chat?c={conversation}", "conversation_id": conversation, "badge": 2,
        }])
        headers = self.sent[0]["headers"]
        self.assertEqual((headers["Content-Encoding"], headers["TTL"], headers["Urgency"]), ("aes128gcm", "86400", "high"))
        self.assertTrue(headers["Authorization"].startswith("vapid t="))
        self.assertTrue(headers["Authorization"].endswith(f", k={push.public_key()}"))

        # 下一批只推新消息；条数取会话的全部未读
        await self.say(conversation, "第三条")
        await self.settle()
        self.assertEqual([item["body"] for item in self.to("bob")], ["[2条]第二条 换行", "[3条]第三条"])

        # 在等待期内已读（例如正开着这个会话）就不再推送
        sent = await self.say(conversation, "看到了吗")
        await self.ok("POST", f"/api/chat/conversations/{conversation}/read", "bob", {"message_id": sent["id"]})
        await self.settle()
        self.assertEqual(len(self.to("bob")), 2)

        # 回复对方时自己的消息不推给自己
        await self.say(conversation, "看到了", user="bob")
        await self.settle()
        self.assertEqual([item["body"] for item in self.to("alice")], ["看到了"])
        self.assertEqual(self.to("alice")[0]["badge"], 1)

    async def test_group_notifications_show_sender_mentions_and_total_unread(self):
        group = await self.ok("POST", "/api/chat/groups", "alice", {
            "name": "采购群", "user_ids": [2, 5], "client_id": str(uuid4()),
        })
        direct = (await self.ok("POST", "/api/chat/direct", "bob", {"user_id": 5}))["id"]
        await self.say(direct, "单聊未读", user="bob")
        for user in ("bob", "carol"):
            await self.subscribe(user)
        await self.say(group["id"], "@Carol 螺纹钢到货了", mentions=[{"type": "user", "id": 5}])
        await self.settle()
        carol = [item for item in self.to("carol") if item["conversation_id"] == group["id"]]
        self.assertEqual(len(carol), 1)
        self.assertEqual((carol[0]["title"], carol[0]["body"]), ("采购群", "[有人@我]Alice：@Carol 螺纹钢到货了"))
        # 角标与会话列表的未读总数一致（群里的系统提示也算未读，另有单聊里的 1 条）
        self.assertEqual(carol[0]["badge"], await self.unread("carol"))
        self.assertGreaterEqual(carol[0]["badge"], 2)
        self.assertEqual([item["body"] for item in self.to("bob")], ["Alice：@Carol 螺纹钢到货了"])

        # 停用的账号和已退群的成员不再收到推送
        async with self.sessions.begin() as session:
            await session.execute(update(UserModel).where(UserModel.id == 2).values(available=False))
        await self.ok("DELETE", f"/api/chat/groups/{group['id']}/members/5", "carol")
        before = len(self.sent)
        await self.say(group["id"], "还有人吗")
        await self.settle()
        self.assertEqual(len(self.sent), before)

    async def test_system_notices_do_not_pop_up_and_long_text_is_trimmed(self):
        group = await self.ok("POST", "/api/chat/groups", "alice", {
            "name": "仓库群", "user_ids": [2], "client_id": str(uuid4()),
        })
        await self.subscribe("bob")
        await self.ok("PATCH", f"/api/chat/groups/{group['id']}", "alice", {"name": "仓库二群"})
        await self.settle()
        self.assertEqual(self.sent, [])
        await self.say(group["id"], "长" * 300)
        await self.settle()
        body = self.to("bob")[0]["body"]
        self.assertEqual(len(body), push.PREVIEW_CHARS)
        # 改群名等系统提示计入未读数，但不算进「[n条]」
        self.assertGreater(await self.unread("bob", group["id"]), 1)
        self.assertTrue(body.startswith("Alice：长") and body.endswith("…"), body)

    async def test_bot_messages_from_the_webhook_are_pushed(self):
        group = await self.ok("POST", "/api/chat/groups", "alice", {"user_ids": [2], "client_id": str(uuid4())})
        bot = await self.ok("POST", f"/api/chat/groups/{group['id']}/bots", "alice", {"name": "库存助手"})
        await self.subscribe("bob")
        status, payload = await self.request("POST", bot["webhook_path"], None, {
            "msgtype": "markdown", "markdown": {"title": "日报", "text": "## 今日入库\n- **螺纹钢** [明细](https://x.example/a)"},
        })
        self.assertEqual(payload["code"], 200, payload)
        await self.settle()
        self.assertEqual([item["body"] for item in self.to("bob")], ["库存助手：今日入库 螺纹钢 明细"])

    async def test_expired_and_failing_devices_are_cleaned_up(self):
        conversation = (await self.ok("POST", "/api/chat/direct", "alice", {"user_id": 2}))["id"]
        gone = await self.subscribe("bob", "gone")
        flaky = await self.subscribe("bob", "flaky")
        offline = await self.subscribe("bob", "offline")
        self.responses = {
            gone.endpoint: (410, b""),
            flaky.endpoint: (403, b'{"reason":"BadJwtToken"}'),
            offline.endpoint: OutboundError("请求超时"),
        }
        await self.say(conversation, "在吗")
        await self.settle()
        rows = {row.endpoint: row for row in await self.rows()}
        self.assertNotIn(gone.endpoint, rows)
        self.assertEqual((rows[flaky.endpoint].failures, rows[flaky.endpoint].last_error),
                         (1, '推送服务返回 403 {"reason":"BadJwtToken"}'))
        self.assertEqual((rows[offline.endpoint].failures, rows[offline.endpoint].last_error), (1, "请求超时"))
        async with self.sessions.begin() as session:
            await session.execute(update(ChatPushSubscription).where(
                ChatPushSubscription.endpoint == flaky.endpoint,
            ).values(failures=push.MAX_FAILURES - 1))
        self.responses.pop(offline.endpoint)
        await self.say(conversation, "再试一次")
        await self.settle()
        rows = {row.endpoint: row for row in await self.rows()}
        self.assertEqual(set(rows), {offline.endpoint})
        self.assertEqual((rows[offline.endpoint].failures, rows[offline.endpoint].last_error), (0, None))

    async def test_test_notification_goes_to_the_requesting_device(self):
        status, payload = await self.request("POST", "/api/chat/push/test", "alice", {})
        self.assertEqual(payload["code"], 400)
        phone = await self.subscribe("alice", "phone")
        await self.subscribe("alice", "laptop")
        data = await self.ok("POST", "/api/chat/push/test", "alice", {"endpoint": phone.endpoint})
        self.assertEqual(data, {"sent": 1, "failed": 0})
        self.assertEqual([item["title"] for item in self.to("phone")], ["新消息通知已开启"])
        self.assertEqual(self.to("laptop"), [])
        self.responses = {phone.endpoint: (500, b"")}
        status, payload = await self.request("POST", "/api/chat/push/test", "alice", {"endpoint": phone.endpoint})
        self.assertEqual(payload["code"], 502)

    async def test_disabled_scheduler_and_restart_do_not_push(self):
        await push.scheduler.stop()
        conversation = (await self.ok("POST", "/api/chat/direct", "alice", {"user_id": 2}))["id"]
        await self.subscribe("bob")
        await self.say(conversation, "服务未启动推送时")
        await self.settle()
        self.assertEqual(self.sent, [])
        async with self.sessions() as session:
            self.assertEqual(await session.scalar(select(func.count()).select_from(ChatPushSubscription)), 1)


class PushCryptoTest(TestCase):
    def test_vapid_key_is_stable_per_secret_and_endpoints_are_allow_listed(self):
        first = push._vapid_key("a" * 64)
        self.assertEqual(
            first.private_numbers().private_value, push._vapid_key("a" * 64).private_numbers().private_value,
        )
        self.assertNotEqual(
            first.private_numbers().private_value, push._vapid_key("b" * 64).private_numbers().private_value,
        )
        self.assertTrue(push.allowed_endpoint("https://web.push.apple.com/QGu"))
        self.assertTrue(push.allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc"))
        self.assertFalse(push.allowed_endpoint("https://web.push.apple.com:99999/x"))
        self.assertFalse(push.allowed_endpoint("https://notify.windows.com.attacker.example/x"))

    def test_payload_decrypts_with_the_receiver_key(self):
        device = Device()
        plain = json.dumps({"title": "张三", "body": "你好"}, ensure_ascii=False).encode()
        body = push.encrypt(plain, _b64(device.point), _b64(device.secret))
        self.assertEqual(device.decrypt(body), {"title": "张三", "body": "你好"})
