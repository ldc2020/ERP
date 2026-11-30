"""智能进货：识别结果解析、资料匹配、必填校验、权限，以及从照片到收货单与入库的完整流程。

视觉模型用桩函数代替；真实识别用 `python main.py check-ai` 验证。
"""

import io
import tempfile
from decimal import Decimal
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

from app.core.config import settings
from app.modules.intake import service, vision
from app.modules.intake.prompt import SYSTEM_PROMPT
from app.modules.intake.schema import RecognitionError, extract_json, normalize, parse_date, parse_decimal
from app.modules.intake.vision import Recognition
from tests.test_trade_batch1 import POSTGRES_URL, TradeHarness, query


class RecognitionParsingTest(TestCase):
    def test_numbers_dates_and_fenced_json_are_cleaned(self):
        self.assertEqual(parse_decimal("１,２５０.５元", 3), "1250.500")
        self.assertEqual(parse_decimal("¥ 200", 4), "200.0000")
        self.assertIsNone(parse_decimal("约十吨", 3))
        self.assertIsNone(parse_decimal("-3", 3))
        self.assertEqual(parse_date("2026年11月3日"), "2026-11-03")
        self.assertEqual(parse_date("2026/11/30 15:00"), "2026-11-30")
        self.assertIsNone(parse_date("2026-13-40"))
        self.assertEqual(extract_json('结果如下：\n```json\n{"lines": []}\n```')["lines"], [])
        with self.assertRaises(RecognitionError):
            extract_json("看不清")

    def test_normalize_drops_empty_lines_and_remaps_uncertain_fields(self):
        result = normalize({
            "supplier": {"name": " 华东钢材 有限公司 ", "phone": None},
            "business_date": "无法辨认",
            "lines": [{}, {"name": "螺纹钢", "quantity": "10.5", "unit_price": "两百"}, "bad"],
            "uncertain": ["lines[1].quantity", "supplier.name", "lines[0].name"],
        })
        self.assertEqual(result["supplier"]["name"], "华东钢材 有限公司")
        self.assertEqual(len(result["lines"]), 1)
        self.assertEqual(result["lines"][0]["quantity"], "10.500")
        self.assertIsNone(result["lines"][0]["unit_price"])
        self.assertEqual(result["uncertain"], ["business_date", "lines[0].quantity", "lines[0].unit_price", "supplier.name"])

    def test_prompt_contract_matches_normalized_fields(self):
        template = extract_json(SYSTEM_PROMPT)
        self.assertEqual(set(template), set(normalize({})))
        self.assertEqual(set(template["lines"][0]), {"name", "spec", "unit", "quantity", "unit_price", "amount"})

    def test_order_discount_is_split_into_line_prices(self):
        result = normalize({
            "lines": [
                {"name": "螺纹钢", "quantity": "3", "unit_price": "100", "amount": "300"},
                {"name": "盘条", "quantity": "2", "unit_price": "50"},  # 没有金额时按 数量 × 单价 计
            ],
            "discount": "￥40", "total_amount": "360", "remark": "满400减40",
        })
        lines = result["lines"]
        self.assertEqual([(line["unit_price"], line["amount"]) for line in lines], [("90.0000", "270.00"), ("45.0000", "90.00")])
        self.assertEqual(result["discount"], "40.00")
        self.assertEqual(result["remark"], "整单优惠 40.00 元已按金额比例分摊到各行单价；满400减40")

    def test_discount_rounding_lands_on_the_largest_line(self):
        result = normalize({
            "lines": [
                {"name": "A", "quantity": "1", "amount": "1.00"},
                {"name": "B", "quantity": "1", "amount": "1.00"},
                {"name": "C", "quantity": "3", "amount": "4.00"},
            ],
            "discount": "1", "total_amount": "5",
        })
        # 各行按比例四舍五入后是 0.17 + 0.17 + 0.67 = 1.01，多出的 0.01 从金额最大的 C 行退回
        amounts = [line["amount"] for line in result["lines"]]
        self.assertEqual(amounts, ["0.83", "0.83", "3.34"])
        self.assertEqual(sum(Decimal(item) for item in amounts), Decimal("5.00"))
        self.assertEqual(result["lines"][2]["unit_price"], "1.1133")

    def test_discount_is_not_taken_twice_or_split_without_quantities(self):
        paid = normalize({  # 天猫订单：行上已是实付价，模型又报了优惠
            "lines": [{"name": "靠垫", "quantity": "1", "unit_price": "126.8", "amount": "126.8"}],
            "discount": "132", "total_amount": "126.8", "remark": "商品原价 258.8，平台优惠 132",
        })
        self.assertEqual((paid["lines"][0]["unit_price"], paid["remark"]), ("126.8000", "商品原价 258.8，平台优惠 132"))
        missing = normalize({
            "lines": [{"name": "螺纹钢", "unit_price": "100", "amount": "300"}], "discount": "40", "total_amount": "260",
        })
        self.assertEqual(missing["lines"][0]["amount"], "300.00")
        self.assertEqual(missing["remark"], "整单优惠 40.00 元未能分摊到各行，请手动调整单价")
        self.assertIsNone(normalize({"lines": [{"name": "A", "quantity": "1", "amount": "5"}], "discount": "0"})["remark"])

    def test_hidden_prices_are_kept_for_staff_without_price_permission(self):
        saved = {"lines": [{"key": "l1", "unit_price": "200.0000", "recognized_amount": "2100.00"}], "recognized_total": "2100.00"}
        merged = service._merge_hidden_prices(saved, {"lines": [{"key": "l1", "unit_price": "1"}, {"key": "l2"}]})
        self.assertEqual([line["unit_price"] for line in merged["lines"]], ["200.0000", None])
        stripped = service._strip_prices({**saved, "warnings": ["明细合计 1 与单据合计 2 不符", "没有识别到商品行"]})
        self.assertEqual((stripped["lines"][0]["unit_price"], stripped["recognized_total"]), (None, None))
        self.assertEqual(stripped["warnings"], ["没有识别到商品行"])


def jpeg_bytes(color="white") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buffer, format="PNG")
    return buffer.getvalue()


@skipUnless(POSTGRES_URL, "Set CHAT_TEST_POSTGRES_URL to run disposable PostgreSQL integration tests")
class IntakeFlowTest(TradeHarness):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.storage = tempfile.TemporaryDirectory()
        self.result = None
        self.patches = [
            patch.object(service, "session_factory", self.sessions),
            patch.object(settings, "INTAKE_DATA_DIR", self.storage.name),
            patch.object(vision, "configured", lambda: True),
            patch.object(vision, "recognize", self.fake_recognize),
        ]
        for item in self.patches:
            item.start()

    async def asyncTearDown(self):
        for item in self.patches:
            item.stop()
        self.storage.cleanup()
        await super().asyncTearDown()

    async def fake_recognize(self, images):
        self.assertTrue(all(image.startswith(b"\xff\xd8") for image in images), "照片应统一转成 JPEG")
        if isinstance(self.result, Exception):
            raise self.result
        return Recognition(result=normalize(self.result), raw="{}", model="stub-vision", latency_ms=12, tokens=345)

    async def upload(self, user="alice", files=1, manual=False):
        boundary = uuid4().hex
        parts = []
        for index in range(files):
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="p{index}.png"\r\n'
                f"Content-Type: image/png\r\n\r\n".encode() + jpeg_bytes() + b"\r\n"
            )
        if manual:
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="manual"\r\n\r\ntrue\r\n'.encode())
        raw = b"".join(parts) + f"--{boundary}--\r\n".encode()
        return await self.request("POST", "/api/intake/jobs", user, raw=raw,
                                  content_type=f"multipart/form-data; boundary={boundary}".encode())

    async def recognized_job(self, result, user="alice"):
        self.result = result
        status, payload = await self.upload(user)
        self.assertEqual(payload["code"], 200, payload)
        return await self.ok("GET", f"/api/intake/jobs/{payload['data']['id']}", user)

    async def setup_masters(self):
        tag = uuid4().hex[:6]
        unit = await self.ok("POST", "/api/basedata/units", body={"name": f"吨{tag}"})
        goods = await self.ok("POST", "/api/basedata/goods", body={"name": f"螺纹钢{tag}", "spec": "HRB400", "unit_id": unit["id"]})
        supplier = await self.ok("POST", "/api/basedata/partners", body={"name": f"华东钢材{tag}有限公司", "is_supplier": True})
        warehouse = await self.ok("POST", "/api/basedata/warehouses", body={"name": f"一号仓{tag}"})
        return tag, unit, goods, supplier, warehouse

    def delivery(self, tag, **overrides):
        return {
            "supplier": {"name": f"华东钢材{tag}", "phone": "021-5555"},
            "document_no": "SH-08", "business_date": "2026-11-30", "warehouse": f"一号仓{tag}",
            "lines": [
                {"name": f"螺纹钢{tag}", "spec": "HRB400", "unit": f"吨{tag}", "quantity": "10.5", "unit_price": "200", "amount": "2100"},
                {"name": f"盘螺{tag}", "spec": "Φ8", "unit": f"吨{tag}", "quantity": "2", "unit_price": "180.5", "amount": "361"},
            ],
            "total_amount": "2461", "uncertain": ["lines[1].unit_price"],
            **overrides,
        }

    async def test_photo_to_receipt_creates_missing_goods_once(self):
        tag, unit, goods, supplier, warehouse = await self.setup_masters()
        job = await self.recognized_job(self.delivery(tag))
        self.assertEqual((job["status"], job["image_count"], job["tokens"]), ("review", 1, 345))
        draft = job["draft"]
        self.assertEqual((draft["partner"]["mode"], draft["partner"]["id"], draft["partner"]["level"]),
                         ("existing", supplier["id"], "warn"))
        self.assertEqual(draft["warehouse_id"], warehouse["id"])
        self.assertEqual([line["goods"]["mode"] for line in draft["lines"]], ["existing", "new"])
        self.assertEqual(draft["lines"][1]["goods"]["new"]["unit_id"], unit["id"])
        self.assertEqual(draft["lines"][1]["uncertain"], ["unit_price"])
        self.assertEqual(draft["description"], "供货单号 SH-08")

        result = await self.ok("POST", f"/api/intake/jobs/{job['id']}/generate", "alice", {"draft": draft})
        self.assertFalse(result["confirmed"])
        self.assertEqual(len(result["created"]), 1)
        again = await self.ok("POST", f"/api/intake/jobs/{job['id']}/generate", "alice", {"draft": draft})
        self.assertEqual(again["receipt_id"], result["receipt_id"])

        receipt = await self.ok("GET", f"/api/purchase/receipts/{result['receipt_id']}", "alice")
        self.assertEqual(receipt["status"], "draft")
        self.assertEqual(receipt["total_amount"], "2461.00")
        self.assertEqual([line["goods_name"] for line in receipt["lines"]], [goods["name"], f"盘螺{tag}"])
        self.assertIn(job["no"], receipt["description"])

        # 仓管从收货单看到原始照片并确认入库。
        source = await self.ok("GET", f"/api/intake/receipts/{receipt['id']}/source", "bob")
        status, image = await self.request("GET", f"/api/intake/jobs/{source['job_id']}/images/{source['images'][0]}", "bob")
        self.assertEqual((status, image[:2]), (200, b"\xff\xd8"))
        await self.ok("POST", f"/api/purchase/receipts/{receipt['id']}/confirm", "bob")
        self.assertEqual(await self.balance(goods, warehouse), "10.500")

        # 同名同规格的商品不会因为第二张单再建一次。
        second = await self.recognized_job(self.delivery(tag))
        self.assertEqual([line["goods"]["mode"] for line in second["draft"]["lines"]], ["existing", "existing"])

    async def test_required_fields_block_generation_until_fixed(self):
        tag, unit, goods, supplier, warehouse = await self.setup_masters()
        job = await self.recognized_job(self.delivery(
            tag, supplier={"name": None}, warehouse=None,
            lines=[{"name": goods["name"], "spec": "HRB400", "unit": "公斤", "quantity": None, "unit_price": "200"}],
        ))
        draft = job["draft"]
        draft["warehouse_id"] = None  # 不依赖此前测试留下的「上次使用的仓库」
        self.assertEqual(draft["partner"]["mode"], None)
        self.assertIn("基础单位", draft["lines"][0]["warnings"][0])
        status, payload = await self.request("POST", f"/api/intake/jobs/{job['id']}/generate", "alice", {"draft": draft})
        self.assertEqual(payload["code"], 400)
        self.assertIn("还有 4 项需要处理", payload["message"])

        for broken in ({"partner": None, "lines": []}, {**draft, "lines": [1]}, {**draft, "description": "长" * 300000}):
            status, payload = await self.request("PUT", f"/api/intake/jobs/{job['id']}/draft", "alice", {"draft": broken})
            self.assertEqual(payload["code"], 400, payload)
        draft["partner"].update(mode="existing", id=supplier["id"])
        draft["warehouse_id"] = warehouse["id"]
        draft["lines"][0].update(quantity="10500", unit_confirmed=True)
        await self.ok("PUT", f"/api/intake/jobs/{job['id']}/draft", "alice", {"draft": draft})
        saved = await self.ok("GET", f"/api/intake/jobs/{job['id']}", "alice")
        self.assertTrue(saved["draft"]["lines"][0]["unit_confirmed"])
        result = await self.ok("POST", f"/api/intake/jobs/{job['id']}/generate", "alice", {"draft": saved["draft"]})
        receipt = await self.ok("GET", f"/api/purchase/receipts/{result['receipt_id']}", "alice")
        self.assertEqual(receipt["lines"][0]["quantity"], "10500.000")

    async def test_direct_stock_in_needs_confirm_permission_and_prices(self):
        tag, unit, goods, supplier, warehouse = await self.setup_masters()
        delivery = self.delivery(tag, lines=[self.delivery(tag)["lines"][0]])
        job = await self.recognized_job(delivery)
        status, payload = await self.request("POST", f"/api/intake/jobs/{job['id']}/generate", "alice",
                                             {"draft": job["draft"], "confirm": True})
        self.assertEqual(payload["code"], 403)

        job = await self.recognized_job(delivery, user="admin")
        draft = job["draft"]
        draft["lines"][0]["unit_price"] = None
        status, payload = await self.request("POST", f"/api/intake/jobs/{job['id']}/generate", "admin",
                                             {"draft": draft, "confirm": True})
        self.assertIn("直接入库前需要填写单价", payload["message"])
        draft["lines"][0]["unit_price"] = "200"
        result = await self.ok("POST", f"/api/intake/jobs/{job['id']}/generate", "admin", {"draft": draft, "confirm": True})
        self.assertTrue(result["confirmed"])
        self.assertEqual(await self.balance(goods, warehouse), "10.500")

    async def test_new_master_data_needs_its_own_permission(self):
        tag, unit, goods, supplier, warehouse = await self.setup_masters()
        status, payload = await self.upload("bob")
        self.assertEqual(payload["code"], 403)  # 仓管员没有智能进货
        # dave：能用智能进货、能录收货单和价格，但没有「识别时新建商品与供应商」
        query(self.name, "INSERT INTO system_role (name, \"order\", data_scope, available) VALUES ('录入员', 20, 1, true)")
        role = query(self.name, "SELECT id FROM system_role WHERE name = '录入员'")[0][0]
        query(self.name, """INSERT INTO system_role_menus (role_id, menu_id)
            SELECT %s, id FROM system_menu WHERE permission IN
            ('intake:job:use', 'purchase:receipt:create', 'purchase:receipt:query', 'purchase:receipt:price')
            OR route_path IN ('/trade', '/purchase')""", (role,))
        query(self.name, "INSERT INTO system_user_roles (user_id, role_id) SELECT id, %s FROM \"system_user\" WHERE username = 'dave'", (role,))

        job = await self.recognized_job(self.delivery(tag, supplier={"name": f"新供应商{tag}"}), user="dave")
        self.assertEqual(job["draft"]["partner"]["mode"], "new")
        self.assertFalse(job["can_create_master"])
        status, payload = await self.request("POST", f"/api/intake/jobs/{job['id']}/generate", "dave", {"draft": job["draft"]})
        self.assertIn("新建供应商需要「识别时新建商品与供应商」权限", payload["message"])
        draft = job["draft"]
        draft["partner"].update(mode="existing", id=supplier["id"])
        draft["lines"] = draft["lines"][:1]
        result = await self.ok("POST", f"/api/intake/jobs/{job['id']}/generate", "dave", {"draft": draft})
        self.assertEqual(result["created"], [])

    async def test_failures_retry_quota_and_manual_entry(self):
        self.result = RecognitionError("识别服务请求超时")
        status, payload = await self.upload()
        job = await self.ok("GET", f"/api/intake/jobs/{payload['data']['id']}", "alice")
        self.assertEqual((job["status"], job["error"]), ("failed", "识别服务请求超时"))
        tag = uuid4().hex[:6]
        self.result = self.delivery(tag)
        retried = await self.ok("POST", f"/api/intake/jobs/{job['id']}/recognize", "alice")
        self.assertEqual(retried["status"], "recognizing")
        self.assertEqual((await self.ok("GET", f"/api/intake/jobs/{job['id']}", "alice"))["status"], "review")

        with patch.object(settings, "AI_INTAKE_DAILY_LIMIT", await self._used()):
            status, payload = await self.upload()
            self.assertIn("上限", payload["message"])
        status, payload = await self.upload(files=6)
        self.assertIn("最多上传 5 张", payload["message"])
        with patch.object(vision, "configured", lambda: False):
            status, payload = await self.upload()
            self.assertIn("尚未配置识别服务", payload["message"])
            manual = await self.upload(files=0, manual=True)
            self.assertEqual(manual[1]["data"]["status"], "review")

        self.assertEqual(await service.fail_interrupted_jobs(), 0)
        listing = await self.ok("GET", "/api/intake/jobs?mine=true", "alice")
        self.assertGreaterEqual(listing["total"], 2)

    async def _used(self):
        return (await self.ok("GET", "/api/intake/status", "alice"))["used_today"]
