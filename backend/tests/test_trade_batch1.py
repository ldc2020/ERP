"""第一批（基础资料、库存、采购收货、模块清单）的真实 API / PostgreSQL 回归。

与聊天测试相同，使用 CHAT_TEST_POSTGRES_URL 指向的维护库，每个测试类创建并删除自己的数据库。
"""

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from unittest import IsolatedAsyncioTestCase, TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

import psycopg2
from fastapi import FastAPI
from pydantic import PostgresDsn
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.dependencies import session_getter
from app.core.init_app import register_exceptions
from app.core.security import create_jwt_token
from app.modules.registry import build_module_router, resolve_modules
from app.schemas.system import JWTPayload


POSTGRES_URL = os.environ.get("CHAT_TEST_POSTGRES_URL")
ADMIN_PASSWORD = "unit-test-admin-password"


def _maintenance_url():
    return make_url(POSTGRES_URL).set(drivername="postgresql")


def create_database(prefix: str) -> str:
    name = f"{prefix}_{uuid4().hex}"
    connection = psycopg2.connect(_maintenance_url().render_as_string(hide_password=False))
    try:
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE "{name}"')
    finally:
        connection.close()
    return name


def drop_database(name: str) -> None:
    connection = psycopg2.connect(_maintenance_url().render_as_string(hide_password=False))
    try:
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    finally:
        connection.close()


def database_url(name: str, driver: str) -> str:
    return _maintenance_url().set(database=name, drivername=driver).render_as_string(hide_password=False)


def run_init(name: str, modules=None) -> None:
    """按指定模块集合执行真实的初始化流程。"""

    from app.scripts.initialize import main as initialize

    resolved = tuple(resolve_modules(modules))
    with patch.object(settings, "SQL_DB_URL", PostgresDsn(database_url(name, "postgresql+asyncpg"))), \
            patch.object(initialize, "enabled_modules", return_value=resolved), \
            patch.dict(os.environ, {"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": ADMIN_PASSWORD}):
        initialize.InitializeData().run()


def query(name: str, sql: str, params=None):
    connection = psycopg2.connect(database_url(name, "postgresql"))
    try:
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall() if cursor.description else None
    finally:
        connection.close()


@skipUnless(POSTGRES_URL, "Set CHAT_TEST_POSTGRES_URL to run disposable PostgreSQL integration tests")
class ModuleInstallTest(TestCase):
    def setUp(self):
        self.name = create_database("erp_modules_test")

    def tearDown(self):
        drop_database(self.name)

    def test_dependencies_are_checked_before_touching_the_database(self):
        with self.assertRaisesRegex(ValueError, "依赖"):
            resolve_modules("purchase")
        with self.assertRaisesRegex(ValueError, "未知模块"):
            resolve_modules("basedata,warehouse")
        self.assertEqual([item.key for item in resolve_modules("")], ["chat", "workplace"])

    def test_old_instance_upgrade_keeps_roles_and_adds_modules_once(self):
        run_init(self.name, modules="")  # 相当于第一批之前的实例：只有核心功能
        self.assertEqual(query(self.name, "SELECT to_regclass('purchase_receipt')"), [(None,)])
        core_menus = query(self.name, "SELECT count(*) FROM system_menu")[0][0]
        query(self.name, "INSERT INTO system_role (name, \"order\", data_scope, available) VALUES ('自建岗位', 9, 1, true)")
        custom_role = query(self.name, "SELECT id FROM system_role WHERE name = '自建岗位'")[0][0]
        query(self.name, "INSERT INTO system_role_menus (role_id, menu_id) VALUES (%s, 2)", (custom_role,))

        run_init(self.name)
        run_init(self.name)

        self.assertEqual(query(self.name, "SELECT count(*) FROM system_menu")[0][0], core_menus + 24)
        self.assertEqual(
            query(self.name, "SELECT menu_id FROM system_role_menus WHERE role_id = %s", (custom_role,)), [(2,)],
        )
        self.assertEqual(
            sorted(row[0] for row in query(self.name, "SELECT name FROM system_role")),
            sorted(["管理员", "董事长", "自建岗位", "采购员", "仓管员", "业务负责人"]),
        )
        self.assertEqual(query(self.name, "SELECT count(*) FROM system_preset_role")[0][0], 3)

        run_init(self.name, modules="basedata")
        self.assertEqual(
            query(self.name, "SELECT key, enabled FROM system_module WHERE key IN ('inventory', 'purchase') ORDER BY key"),
            [("inventory", False), ("purchase", False)],
        )
        self.assertIsNotNone(query(self.name, "SELECT to_regclass('purchase_receipt')")[0][0])
        run_init(self.name)
        self.assertEqual(query(self.name, "SELECT count(*) FROM system_menu")[0][0], core_menus + 24)

    def test_trade_menus_are_grouped_under_one_section(self):
        run_init(self.name)
        rows = query(self.name, """
            SELECT child.name, parent.name, child."order" FROM system_menu child
            JOIN system_menu parent ON parent.id = child.parent_id
            WHERE child.route_path IN ('/basedata', '/purchase', '/inventory') ORDER BY child."order"
        """)
        self.assertEqual(rows, [("采购", "进销存", 2), ("库存", "进销存", 3), ("基础资料", "进销存", 4)])
        self.assertEqual(query(self.name, "SELECT parent_id FROM system_menu WHERE route_path = '/trade'"), [(None,)])

    def test_upgrade_moves_module_roots_into_the_section_and_keeps_role_access(self):
        run_init(self.name)
        # 还原成第一批的样子：三个模块目录在顶层，没有进销存目录，模块版本为 1。
        query(self.name, "UPDATE system_menu SET parent_id = NULL, parent_name = NULL, \"order\" = 10 "
                         "WHERE route_path IN ('/basedata', '/purchase', '/inventory')")
        query(self.name, "DELETE FROM system_menu WHERE route_path = '/trade'")
        query(self.name, "DELETE FROM system_module_menu WHERE module_key = 'basedata' AND menu_key = 'section'")
        query(self.name, "UPDATE system_module SET version = 1 WHERE key IN ('basedata', 'inventory', 'purchase')")
        # 管理员自建的岗位只授权了库存目录和结存页面；另一个目录已被管理员挪到别处。
        query(self.name, "INSERT INTO system_role (name, \"order\", data_scope, available) VALUES ('库存查询', 9, 1, true)")
        role = query(self.name, "SELECT id FROM system_role WHERE name = '库存查询'")[0][0]
        query(self.name, "INSERT INTO system_role_menus (role_id, menu_id) SELECT %s, id FROM system_menu "
                         "WHERE route_path IN ('/inventory', '/inventory/balances')", (role,))
        query(self.name, "UPDATE system_menu SET parent_id = (SELECT id FROM system_menu WHERE route_path = '/dashboard') "
                         "WHERE route_path = '/basedata'")
        before = query(self.name, "SELECT count(*) FROM system_menu")[0][0]

        run_init(self.name)
        run_init(self.name)

        self.assertEqual(query(self.name, "SELECT count(*) FROM system_menu")[0][0], before + 1)
        section = query(self.name, "SELECT id FROM system_menu WHERE route_path = '/trade'")[0][0]
        self.assertEqual(
            query(self.name, "SELECT route_path, parent_id, \"order\" FROM system_menu "
                             "WHERE route_path IN ('/purchase', '/inventory') ORDER BY route_path"),
            [("/inventory", section, 3), ("/purchase", section, 2)],
        )
        self.assertNotEqual(query(self.name, "SELECT parent_id FROM system_menu WHERE route_path = '/basedata'"),
                            [(section,)])
        self.assertEqual(query(self.name, "SELECT count(*) FROM system_role_menus WHERE role_id = %s AND menu_id = %s",
                               (role, section)), [(1,)])
        for preset in ("采购员", "仓管员"):
            self.assertEqual(query(self.name, """
                SELECT count(*) FROM system_role_menus rm JOIN system_role r ON r.id = rm.role_id
                WHERE r.name = %s AND rm.menu_id = %s""", (preset, section)), [(1,)])
        self.assertEqual(
            query(self.name, "SELECT key, version FROM system_module WHERE key IN ('basedata', 'inventory', 'purchase') "
                             "ORDER BY key"),
            [("basedata", 2), ("inventory", 2), ("purchase", 2)],
        )

    def test_menus_deleted_by_admin_are_not_recreated(self):
        run_init(self.name)
        query(self.name, "DELETE FROM system_menu WHERE route_path = '/inventory'")
        before = query(self.name, "SELECT count(*) FROM system_menu")[0][0]
        run_init(self.name)
        self.assertEqual(query(self.name, "SELECT count(*) FROM system_menu")[0][0], before)


class TradeHarness(IsolatedAsyncioTestCase):
    """每个测试类一个临时库：初始化全部模块，alice 采购员、bob 仓管员、carol 业务负责人、dave 无岗位。"""

    @classmethod
    def setUpClass(cls):
        cls.name = create_database("erp_trade_test")
        run_init(cls.name)
        roles = dict(query(cls.name, "SELECT name, id FROM system_role"))
        users = {"alice": "采购员", "bob": "仓管员", "carol": "业务负责人", "dave": None}
        for number, (username, role) in enumerate(users.items(), start=10):
            query(cls.name, (
                'INSERT INTO "system_user" (id, username, password, name, gender, available, is_superuser, dept_id, '
                "created_at, updated_at) VALUES (%s, %s, 'unused', %s, 1, true, false, 1, now(), now())"
            ), (number, username, username.title()))
            if role:
                query(cls.name, "INSERT INTO system_user_roles (user_id, role_id) VALUES (%s, %s)", (number, roles[role]))

    @classmethod
    def tearDownClass(cls):
        drop_database(cls.name)

    async def asyncSetUp(self):
        self.engine = create_async_engine(database_url(self.name, "postgresql+asyncpg"))
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.app = FastAPI()
        register_exceptions(self.app)
        from app.api.system import SystemRouter
        self.app.include_router(SystemRouter, prefix="/api/system")
        self.app.include_router(build_module_router(resolve_modules(None)), prefix="/api")

        async def test_session():
            async with self.sessions() as session:
                async with session.begin():
                    yield session

        self.app.dependency_overrides[session_getter] = test_session
        self.no_log = patch.object(settings, "OPERATION_LOG_RECORD", False)
        self.no_log.start()

    async def asyncTearDown(self):
        self.no_log.stop()
        await self.engine.dispose()

    async def request(self, method, path, user="admin", body=None, raw=None, content_type=b"application/json"):
        path, _, query_string = path.partition("?")
        headers = [(b"content-type", content_type)]
        token = create_jwt_token(JWTPayload(
            sub=user, is_refresh=False, exp=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        headers.append((b"authorization", f"Bearer {token}".encode()))
        messages = []
        received = False

        async def receive():
            nonlocal received
            if received:
                # 响应发完之前客户端一直在线；文件响应会同时监听断开
                await asyncio.Event().wait()
            received = True
            if raw is not None:
                return {"type": "http.request", "body": raw}
            return {"type": "http.request", "body": json.dumps(body).encode() if body is not None else b""}

        async def send(message):
            messages.append(message)

        await self.app({
            "type": "http", "http_version": "1.1", "method": method,
            "scheme": "http", "path": path, "raw_path": path.encode(),
            "query_string": query_string.encode(), "headers": headers,
            "client": ("127.0.0.1", 12345), "server": ("test", 80),
        }, receive, send)
        status = next(item["status"] for item in messages if item["type"] == "http.response.start")
        content = b"".join(item.get("body", b"") for item in messages if item["type"] == "http.response.body")
        start = next(item for item in messages if item["type"] == "http.response.start")
        if dict(start.get("headers", [])).get(b"content-type", b"").startswith(b"image/"):
            return status, content
        payload = json.loads(content)
        return status, payload

    async def ok(self, method, path, user="admin", body=None):
        status, payload = await self.request(method, path, user, body)
        self.assertEqual((status, payload["code"]), (200, 200), payload)
        return payload["data"]

    async def master_data(self):
        tag = uuid4().hex[:6]
        unit = await self.ok("POST", "/api/basedata/units", body={"name": f"吨{tag}"})
        goods = await self.ok("POST", "/api/basedata/goods", body={"name": f"白泥{tag}", "spec": "一级", "unit_id": unit["id"]})
        supplier = await self.ok("POST", "/api/basedata/partners", body={"name": f"供应商{tag}", "is_supplier": True})
        warehouse = await self.ok("POST", "/api/basedata/warehouses", body={"name": f"一号仓{tag}"})
        return unit, goods, supplier, warehouse

    async def draft(self, goods, supplier, warehouse, quantity="10.500", price="200", user="alice"):
        line = {"goods_id": goods["id"], "quantity": quantity}
        if price is not None:
            line["unit_price"] = price
        return await self.ok("POST", "/api/purchase/receipts", user, {
            "partner_id": supplier["id"], "warehouse_id": warehouse["id"], "business_date": "2026-11-30",
            "lines": [line],
        })

    async def balance(self, goods, warehouse, user="bob"):
        rows = await self.ok("GET", f"/api/inventory/balances?goods_id={goods['id']}&warehouse_id={warehouse['id']}&include_zero=true", user)
        return rows[0]["quantity"] if rows else "0.000"



@skipUnless(POSTGRES_URL, "Set CHAT_TEST_POSTGRES_URL to run disposable PostgreSQL integration tests")
class TradeFlowTest(TradeHarness):
    async def test_batch_one_acceptance_receipt_to_ledger(self):
        unit, goods, supplier, warehouse = await self.master_data()
        self.assertTrue(goods["code"].startswith("SP"))

        receipt = await self.draft(goods, supplier, warehouse)
        self.assertEqual(receipt["total_amount"], "2100.00")
        self.assertEqual(receipt["lines"][0]["amount"], "2100.00")
        self.assertEqual(await self.balance(goods, warehouse), "0.000")

        pending = await self.ok("GET", "/api/purchase/receipts/pending", "bob")
        self.assertIn(receipt["id"], [item["id"] for item in pending["to_confirm"]["items"]])
        self.assertNotIn("total_amount", pending["to_confirm"]["items"][0])

        confirmed = await self.ok("POST", f"/api/purchase/receipts/{receipt['id']}/confirm", "bob")
        self.assertEqual(confirmed["status"], "confirmed")
        self.assertFalse(confirmed["show_price"])
        self.assertNotIn("unit_price", confirmed["lines"][0])
        self.assertEqual(await self.balance(goods, warehouse), "10.500")

        ledger = await self.ok("GET", f"/api/inventory/ledger?goods_id={goods['id']}", "bob")
        self.assertEqual(ledger["total"], 1)
        entry = ledger["items"][0]
        self.assertEqual((entry["source_type"], entry["source_id"], entry["source_no"]),
                         ("purchase_receipt", receipt["id"], receipt["no"]))
        self.assertEqual(entry["balance_after"], "10.500")

        detail = await self.ok("GET", f"/api/purchase/receipts/{entry['source_id']}", "carol")
        self.assertEqual(detail["lines"][0]["unit_price"], "200.0000")
        self.assertTrue(detail["can_reverse"])

        status, _ = await self.request("PUT", f"/api/basedata/goods/{goods['id']}", body={
            "name": goods["name"], "unit_id": (await self.ok("POST", "/api/basedata/units", body={"name": f"件{uuid4().hex[:6]}"}))["id"],
        })
        self.assertEqual(status, 409)
        renamed = await self.ok("PUT", f"/api/basedata/goods/{goods['id']}", body={
            "name": "改名后的白泥", "unit_id": unit["id"], "code": goods["code"],
        })
        self.assertTrue(renamed["unit_locked"])
        again = await self.ok("GET", f"/api/purchase/receipts/{receipt['id']}", "carol")
        self.assertEqual(again["lines"][0]["goods_name"], goods["name"])

    async def test_concurrent_and_repeated_confirmation_post_once(self):
        _, goods, supplier, warehouse = await self.master_data()
        receipt = await self.draft(goods, supplier, warehouse, quantity="3.250")
        path = f"/api/purchase/receipts/{receipt['id']}/confirm"
        results = await asyncio.gather(self.request("POST", path, "bob"), self.request("POST", path, "bob"))
        self.assertEqual([status for status, _ in results], [200, 200])
        await self.ok("POST", path, "bob")
        self.assertEqual(await self.balance(goods, warehouse), "3.250")
        ledger = await self.ok("GET", f"/api/inventory/ledger?goods_id={goods['id']}", "bob")
        self.assertEqual(ledger["total"], 1)

    async def test_roles_only_reach_their_own_actions(self):
        _, goods, supplier, warehouse = await self.master_data()
        receipt = await self.draft(goods, supplier, warehouse)
        forbidden = [
            ("GET", "/api/purchase/receipts", "dave", None),
            ("POST", f"/api/purchase/receipts/{receipt['id']}/confirm", "alice", None),
            ("POST", "/api/purchase/receipts", "bob", {
                "partner_id": supplier["id"], "warehouse_id": warehouse["id"], "business_date": "2026-11-30",
                "lines": [{"goods_id": goods["id"], "quantity": "1"}],
            }),
            ("POST", "/api/basedata/goods", "alice", {"name": "越权商品", "unit_id": goods["unit_id"]}),
            ("POST", f"/api/purchase/receipts/{receipt['id']}/reverse", "bob", {"reason": "测试"}),
            ("GET", "/api/basedata/options", "dave", None),
        ]
        for method, path, user, body in forbidden:
            status, payload = await self.request(method, path, user, body)
            self.assertEqual(status, 403, (path, user, payload))

        info = await self.ok("GET", "/api/system/user/current/info", "alice")
        paths = {menu["route_path"] for menu in info["menus"]}
        self.assertTrue({"/purchase", "/purchase/receipts", "/dashboard/workplace", "/inventory/balances"} <= paths)
        self.assertNotIn("/inventory/openings", paths)
        self.assertNotIn("/system/user", paths)

        options = await self.ok("GET", "/api/basedata/options", "alice")
        self.assertIn(goods["id"], [item["id"] for item in options["goods"]])

    async def test_unpriced_lines_block_confirmation_until_priced(self):
        _, goods, supplier, warehouse = await self.master_data()
        receipt = await self.draft(goods, supplier, warehouse, price=None)
        self.assertIsNone(receipt["total_amount"])
        status, payload = await self.request("POST", f"/api/purchase/receipts/{receipt['id']}/confirm", "bob")
        self.assertEqual(status, 400)
        self.assertIn("第 1 行未填写单价", payload["message"])
        self.assertEqual(await self.balance(goods, warehouse), "0.000")

    async def test_reversal_returns_stock_once_and_refuses_when_stock_is_short(self):
        _, goods, supplier, warehouse = await self.master_data()
        first = await self.draft(goods, supplier, warehouse, quantity="5")
        await self.ok("POST", f"/api/purchase/receipts/{first['id']}/confirm", "bob")
        reversed_receipt = await self.ok("POST", f"/api/purchase/receipts/{first['id']}/reverse", "carol", {"reason": "供应商送错货"})
        self.assertEqual(reversed_receipt["status"], "reversed")
        await self.ok("POST", f"/api/purchase/receipts/{first['id']}/reverse", "carol", {"reason": "重复提交"})
        self.assertEqual(await self.balance(goods, warehouse), "0.000")
        ledger = await self.ok("GET", f"/api/inventory/ledger?goods_id={goods['id']}", "bob")
        self.assertEqual([item["quantity"] for item in ledger["items"]], ["-5.000", "5.000"])

        second = await self.draft(goods, supplier, warehouse, quantity="5")
        await self.ok("POST", f"/api/purchase/receipts/{second['id']}/confirm", "bob")
        query(self.name, "UPDATE inventory_balance SET quantity = 2 WHERE goods_id = %s", (goods["id"],))
        status, payload = await self.request("POST", f"/api/purchase/receipts/{second['id']}/reverse", "carol", {"reason": "测试"})
        self.assertEqual(status, 409)
        self.assertIn("库存不足", payload["message"])
        detail = await self.ok("GET", f"/api/purchase/receipts/{second['id']}", "carol")
        self.assertEqual(detail["status"], "confirmed")
        self.assertEqual(await self.balance(goods, warehouse), "2.000")

    async def test_opening_stock_can_be_posted_once_per_goods_and_warehouse(self):
        _, goods, _, warehouse = await self.master_data()
        body = {
            "warehouse_id": warehouse["id"], "cutover_date": "2026-11-30", "source": "旧账 11 月盘点",
            "lines": [{"goods_id": goods["id"], "quantity": "8.125"}],
        }
        opening = await self.ok("POST", "/api/inventory/openings", "bob", body)
        await self.ok("POST", f"/api/inventory/openings/{opening['id']}/confirm", "bob")
        self.assertEqual(await self.balance(goods, warehouse), "8.125")
        duplicate = await self.ok("POST", "/api/inventory/openings", "bob", body)
        status, payload = await self.request("POST", f"/api/inventory/openings/{duplicate['id']}/confirm", "bob")
        self.assertEqual(status, 409, payload)
        self.assertEqual(await self.balance(goods, warehouse), "8.125")

    async def test_referenced_master_data_can_only_be_disabled(self):
        unit, goods, supplier, warehouse = await self.master_data()
        receipt = await self.draft(goods, supplier, warehouse)
        await self.ok("POST", f"/api/purchase/receipts/{receipt['id']}/confirm", "bob")
        status, payload = await self.request("DELETE", f"/api/basedata/goods/{goods['id']}")
        self.assertEqual(status, 409, payload)
        await self.ok("PUT", f"/api/basedata/goods/{goods['id']}", body={
            "name": goods["name"], "unit_id": unit["id"], "code": goods["code"], "available": False,
        })
        options = await self.ok("GET", "/api/basedata/options", "alice")
        self.assertNotIn(goods["id"], [item["id"] for item in options["goods"]])
        detail = await self.ok("GET", f"/api/purchase/receipts/{receipt['id']}", "carol")
        self.assertEqual(detail["lines"][0]["goods_name"], goods["name"])

    async def test_disabled_module_menus_are_hidden(self):
        from app.modules import registry

        with patch.object(registry, "enabled_modules", return_value=tuple(resolve_modules("basedata"))):
            info = await self.ok("GET", "/api/system/user/current/info", "alice")
        paths = {menu["route_path"] for menu in info["menus"]}
        self.assertNotIn("/purchase/receipts", paths)
        self.assertNotIn("/inventory/balances", paths)
        self.assertIn("/dashboard/workplace", paths)
