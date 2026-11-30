"""群聊、未读与 @ 的真实 API / PostgreSQL 回归，以及从第一版聊天表结构升级。"""

import asyncio
from unittest import TestCase, skipUnless
from uuid import uuid4

from sqlalchemy import insert

from app.models.system import UserModel
from tests.test_chat import POSTGRES_URL, ChatHarness
from tests.test_trade_batch1 import create_database, drop_database, query, run_init


@skipUnless(POSTGRES_URL, "Set CHAT_TEST_POSTGRES_URL to run disposable PostgreSQL integration tests")
class ChatGroupTest(ChatHarness):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        async with self.sessions.begin() as session:
            await session.execute(insert(UserModel), [
                {"id": 5, "username": "carol", "name": "Carol", "password": "private-hash", "available": True,
                 "is_superuser": False, "dept_id": 1},
                {"id": 6, "username": "dave", "name": "Dave", "password": "private-hash", "available": True,
                 "is_superuser": False, "dept_id": 1},
            ])

    async def ok(self, method, path, user="alice", body=None):
        status, payload = await self.request(method, path, user, body)
        self.assertEqual((status, payload["code"]), (200, 200), payload)
        return payload["data"]

    async def fails(self, method, path, user="alice", body=None, code=400):
        status, payload = await self.request(method, path, user, body)
        self.assertEqual(payload["code"], code, payload)
        return payload

    async def group(self, user_ids=(2, 5), user="alice", name=None):
        return await self.ok("POST", "/api/chat/groups", user, {
            "name": name, "user_ids": list(user_ids), "client_id": str(uuid4()),
        })

    async def say(self, conversation, content, user="alice", mentions=()):
        return await self.ok("POST", f"/api/chat/conversations/{conversation}/messages", user, {
            "content": content, "client_id": str(uuid4()), "mentions": list(mentions),
        })

    async def history(self, conversation, user="alice"):
        return (await self.ok("GET", f"/api/chat/conversations/{conversation}/messages", user))["items"]

    async def listing(self, user):
        return {item["id"]: item for item in await self.ok("GET", "/api/chat/conversations", user)}

    async def test_group_creation_is_idempotent_and_announced(self):
        body = {"user_ids": [2, 5, 2, 1], "client_id": str(uuid4())}
        first = await self.ok("POST", "/api/chat/groups", "alice", body)
        again = await self.ok("POST", "/api/chat/groups", "alice", body)
        self.assertEqual(first["id"], again["id"])
        self.assertEqual((first["kind"], first["name"], first["member_count"], first["role"]),
                         ("group", "Alice、鲍勃、Carol", 3, "owner"))
        members = await self.ok("GET", f"/api/chat/conversations/{first['id']}/members", "bob")
        self.assertEqual([(item["username"], item["role"]) for item in members],
                         [("alice", "owner"), ("bob", "member"), ("carol", "member")])
        history = await self.history(first["id"], "carol")
        self.assertEqual([(item["sender_type"], item["content"]) for item in history],
                         [("system", "Alice 创建了群聊，邀请 鲍勃、Carol 加入")])
        # 创建者自己的提示不计未读，其他成员各有一条。
        self.assertEqual((await self.listing("alice"))[first["id"]]["unread_count"], 0)
        self.assertEqual((await self.listing("bob"))[first["id"]]["unread_count"], 1)

        await self.fails("POST", "/api/chat/groups", "alice", {"user_ids": [4], "client_id": str(uuid4())})
        await self.fails("POST", "/api/chat/groups", "alice", {"user_ids": [1], "client_id": str(uuid4())})
        await self.fails("POST", "/api/chat/groups", "alice", {"user_ids": [99], "client_id": str(uuid4())}, 404)

    async def test_new_members_only_see_messages_after_joining_and_outsiders_see_nothing(self):
        group = await self.group()
        await self.say(group["id"], "入群前的消息")
        await self.fails("GET", f"/api/chat/conversations/{group['id']}/messages", "dave", code=404)
        await self.fails("GET", f"/api/chat/conversations/{group['id']}/messages", "admin", code=404)

        await self.ok("POST", f"/api/chat/groups/{group['id']}/members", "bob", {"user_ids": [6, 5]})
        dave = await self.history(group["id"], "dave")
        self.assertEqual([item["content"] for item in dave], ["鲍勃 邀请 Dave 加入群聊"])
        self.assertEqual((await self.listing("dave"))[group["id"]]["unread_count"], 1)

        await self.ok("DELETE", f"/api/chat/groups/{group['id']}/members/6", "alice")
        await self.fails("GET", f"/api/chat/conversations/{group['id']}/messages", "dave", code=404)
        self.assertNotIn(group["id"], await self.listing("dave"))
        await self.fails("POST", f"/api/chat/conversations/{group['id']}/messages", "dave",
                         {"content": "还在吗", "client_id": str(uuid4())}, 404)

    async def test_unread_counts_mentions_and_read_position(self):
        group = await self.group()
        await self.ok("POST", f"/api/chat/conversations/{group['id']}/read", "bob",
                      {"message_id": (await self.history(group["id"], "bob"))[-1]["id"]})
        await self.say(group["id"], "大家好")
        message = await self.say(group["id"], "@鲍勃 看一下", mentions=[{"type": "user", "id": 2}])
        self.assertEqual(message["mentions"], [{"type": "user", "id": 2}])

        bob = (await self.listing("bob"))[group["id"]]
        carol = (await self.listing("carol"))[group["id"]]
        self.assertEqual((bob["unread_count"], bob["mentioned_me"]), (2, True))
        self.assertEqual((carol["unread_count"], carol["mentioned_me"]), (3, False))
        self.assertEqual(bob["last_message"]["sender"]["name"], "Alice")
        self.assertEqual((await self.ok("GET", "/api/chat/unread", "carol"))["total"], 3)

        await self.ok("POST", f"/api/chat/conversations/{group['id']}/read", "bob", {"message_id": message["id"]})
        bob = (await self.listing("bob"))[group["id"]]
        self.assertEqual((bob["unread_count"], bob["mentioned_me"]), (0, False))
        # 已读位置不会倒退，也不会超过最新消息。
        await self.ok("POST", f"/api/chat/conversations/{group['id']}/read", "bob", {"message_id": 1})
        result = await self.ok("POST", f"/api/chat/conversations/{group['id']}/read", "bob", {"message_id": 10 ** 9})
        self.assertEqual(result["last_read_id"], message["id"])
        # 自己发的消息不计未读。
        await self.say(group["id"], "收到", "bob")
        self.assertEqual((await self.listing("bob"))[group["id"]]["unread_count"], 0)

    async def test_mentions_are_limited_to_members_and_all_to_owner(self):
        group = await self.group()
        await self.fails("POST", f"/api/chat/conversations/{group['id']}/messages", "alice",
                         {"content": "@Dave", "client_id": str(uuid4()), "mentions": [{"type": "user", "id": 6}]})
        await self.fails("POST", f"/api/chat/conversations/{group['id']}/messages", "bob",
                         {"content": "@所有人", "client_id": str(uuid4()), "mentions": [{"type": "all"}]})
        await self.fails("POST", f"/api/chat/conversations/{group['id']}/messages", "alice",
                         {"content": "@机器人", "client_id": str(uuid4()), "mentions": [{"type": "bot", "id": 1}]})
        await self.say(group["id"], "@所有人 开会", mentions=[{"type": "all"}])
        self.assertTrue((await self.listing("carol"))[group["id"]]["mentioned_me"])

    async def test_owner_only_actions_transfer_leave_and_dissolve(self):
        group = await self.group(name="采购群")
        gid = group["id"]
        await self.fails("PATCH", f"/api/chat/groups/{gid}", "bob", {"name": "改名"}, 403)
        await self.fails("DELETE", f"/api/chat/groups/{gid}/members/5", "bob", code=403)
        await self.fails("DELETE", f"/api/chat/groups/{gid}", "bob", code=403)
        await self.fails("POST", f"/api/chat/groups/{gid}/transfer", "bob", {"user_id": 2}, 403)

        renamed = await self.ok("PATCH", f"/api/chat/groups/{gid}", "alice", {"name": "采购一群", "announcement": "每周一对账"})
        self.assertEqual((renamed["name"], renamed["announcement"]), ("采购一群", "每周一对账"))
        await self.fails("DELETE", f"/api/chat/groups/{gid}/members/1", "alice")  # 群主需先转让
        await self.ok("POST", f"/api/chat/groups/{gid}/transfer", "alice", {"user_id": 2})
        self.assertEqual((await self.listing("bob"))[gid]["role"], "owner")
        await self.ok("DELETE", f"/api/chat/groups/{gid}/members/1", "alice")
        self.assertNotIn(gid, await self.listing("alice"))

        await self.ok("DELETE", f"/api/chat/groups/{gid}", "bob")
        self.assertTrue((await self.listing("carol"))[gid]["dissolved"])
        contents = [item["content"] for item in await self.history(gid, "carol")]
        self.assertEqual(contents[1:], [
            "Alice 将群名改为「采购一群」", "Alice 更新了群公告：每周一对账",
            "Alice 将群主转让给 鲍勃", "Alice 退出了群聊", "鲍勃 解散了群聊",
        ])
        await self.fails("POST", f"/api/chat/conversations/{gid}/messages", "carol",
                         {"content": "还能发吗", "client_id": str(uuid4())})
        await self.fails("POST", f"/api/chat/groups/{gid}/members", "carol", {"user_ids": [6]})

    async def test_concurrent_invites_add_a_member_once(self):
        group = await self.group()
        results = await asyncio.gather(*[
            self.request("POST", f"/api/chat/groups/{group['id']}/members", user, {"user_ids": [6]})
            for user in ("alice", "bob", "carol")
        ])
        self.assertTrue(all(payload["code"] == 200 for _, payload in results), results)
        members = await self.ok("GET", f"/api/chat/conversations/{group['id']}/members", "dave")
        self.assertEqual(len(members), 4)
        invites = [item for item in await self.history(group["id"]) if "邀请 Dave" in item["content"]]
        self.assertEqual(len(invites), 1)

    async def test_direct_chats_appear_in_conversation_list(self):
        direct = await self.ok("POST", "/api/chat/direct", "alice", {"user_id": 2})
        self.assertEqual((direct["kind"], direct["name"], direct["peer"]["username"]), ("direct", "鲍勃", "bob"))
        await self.say(direct["id"], "你好")
        bob = (await self.listing("bob"))[direct["id"]]
        self.assertEqual((bob["name"], bob["unread_count"]), ("Alice", 1))
        await self.fails("POST", f"/api/chat/groups/{direct['id']}/members", "alice", {"user_ids": [5]})


V1_CHAT_DDL = """
DROP TABLE chat_bot_call, chat_member, chat_message, chat_bot, chat_conversation CASCADE;
CREATE TABLE chat_conversation (
    id BIGSERIAL PRIMARY KEY,
    user_low_id BIGINT NOT NULL REFERENCES "system_user" (id) ON DELETE CASCADE,
    user_high_id BIGINT NOT NULL REFERENCES "system_user" (id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT ck_chat_conversation_ordered_users CHECK (user_low_id < user_high_id),
    CONSTRAINT uq_chat_conversation_users UNIQUE (user_low_id, user_high_id)
);
CREATE TABLE chat_message (
    id BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES chat_conversation (id) ON DELETE CASCADE,
    sender_id BIGINT NOT NULL REFERENCES "system_user" (id) ON DELETE CASCADE,
    client_id UUID NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
    CONSTRAINT uq_chat_message_client UNIQUE (conversation_id, sender_id, client_id),
    CONSTRAINT ck_chat_message_content CHECK (char_length(btrim(content)) BETWEEN 1 AND 4000)
);
"""


@skipUnless(POSTGRES_URL, "Set CHAT_TEST_POSTGRES_URL to run disposable PostgreSQL integration tests")
class ChatUpgradeTest(TestCase):
    def setUp(self):
        self.name = create_database("erp_chat_upgrade_test")

    def tearDown(self):
        drop_database(self.name)

    def test_first_version_chat_upgrades_with_members_and_no_backlog(self):
        run_init(self.name, modules="")
        query(self.name, V1_CHAT_DDL)
        query(self.name, "UPDATE system_module SET version = 1 WHERE key = 'chat'")
        columns = [row[0] for row in query(self.name, """SELECT column_name FROM information_schema.columns
            WHERE table_name = 'system_user' AND column_name NOT IN ('id', 'username', 'name')""")]
        copied = ", ".join(f'"{column}"' for column in columns)
        query(self.name, f"""INSERT INTO "system_user" (username, name, {copied})
                             SELECT 'bob', 'Bob', {copied} FROM "system_user" WHERE username = 'admin'""")
        admin, bob = [row[0] for row in query(self.name, 'SELECT id FROM "system_user" ORDER BY id')[:2]]
        query(self.name, "INSERT INTO chat_conversation (user_low_id, user_high_id) VALUES (%s, %s)", (admin, bob))
        for sender, content in ((admin, "你好"), (bob, "收到")):
            query(self.name, "INSERT INTO chat_message (conversation_id, sender_id, client_id, content) "
                             "VALUES (1, %s, gen_random_uuid(), %s)", (sender, content))

        run_init(self.name, modules="")
        run_init(self.name, modules="")

        self.assertEqual(query(self.name, "SELECT version FROM system_module WHERE key = 'chat'"), [(2,)])
        self.assertEqual(query(self.name, "SELECT kind FROM chat_conversation"), [("direct",)])
        self.assertEqual(
            query(self.name, "SELECT user_id, role, last_read_id FROM chat_member ORDER BY user_id"),
            [(admin, "member", 2), (bob, "member", 2)],
        )
        self.assertEqual(query(self.name, "SELECT sender_type, kind, mentions::text FROM chat_message ORDER BY id"),
                         [("user", "text", "[]"), ("user", "text", "[]")])

    def test_instance_from_before_the_module_registry_is_upgraded(self):
        run_init(self.name, modules="")
        query(self.name, V1_CHAT_DDL)
        query(self.name, "DELETE FROM system_module WHERE key = 'chat'")
        run_init(self.name, modules="")
        self.assertEqual(query(self.name, "SELECT version FROM system_module WHERE key = 'chat'"), [(2,)])
        self.assertIsNotNone(query(self.name, "SELECT to_regclass('chat_member')")[0][0])
        self.assertEqual(query(self.name, """SELECT count(*) FROM information_schema.columns
                                            WHERE table_name = 'chat_message' AND column_name = 'mentions'"""), [(1,)])
