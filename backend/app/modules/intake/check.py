"""`python main.py check-ai`：用一张内置样例单据检查识别服务配置。"""

import asyncio
import io
import json

from PIL import Image, ImageDraw, ImageFont

from app.core.config import settings
from app.modules.intake import vision
from app.modules.intake.schema import RecognitionError

SAMPLE_LINES = [
    "DELIVERY NOTE    No. DN-2026-1130",
    "Date: 2026-11-30",
    "Supplier: ACME Steel Co., Ltd.   Tel: 021-5555-0000",
    "",
    "Item            Spec        Unit   Qty     Price    Amount",
    "Rebar           HRB400      t      10.5    200.00   2100.00",
    "Wire rod        Q235 8mm    t      2       180.50   361.00",
    "",
    "Total: 2461.00",
]


def sample_image() -> bytes:
    try:
        font = ImageFont.load_default(size=26)
    except TypeError:  # 旧版 Pillow 没有可缩放的默认字体
        font = ImageFont.load_default()
    image = Image.new("RGB", (1100, 460), "white")
    draw = ImageDraw.Draw(image)
    for row, text in enumerate(SAMPLE_LINES):
        draw.text((40, 30 + row * 44), text, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def run() -> int:
    print(f"识别服务：{vision.endpoint()}  模型：{settings.AI_VISION_MODEL or '（未填写）'}")
    if not vision.configured():
        print("✗ 请在部署配置中填写 AI_VISION_API_KEY 和 AI_VISION_MODEL")
        return 2
    try:
        result = asyncio.run(vision.recognize([sample_image()]))
    except RecognitionError as error:
        print(f"✗ 识别失败：{error}")
        if "400" in str(error) or "image" in str(error).lower():
            print("  如果提示不支持图片，说明这个模型不能识图，请换成支持图片输入的模型")
        return 1
    print(f"✓ 返回 {result.model}，耗时 {result.latency_ms} ms，用量 {result.tokens or '未知'} tokens")
    print(json.dumps(result.result, ensure_ascii=False, indent=2))
    supplier = (result.result.get("supplier") or {}).get("name") or ""
    if "ACME" not in supplier.upper() or len(result.result.get("lines") or []) < 2:
        print("! 能调用，但样例单据没有完整识别出来，请留意实际识别效果")
        return 1
    print("✓ 样例单据的供应商和两行商品都已识别，配置可用")
    return 0
