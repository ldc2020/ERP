"""视觉模型输出的约定格式（v1）与宽松解析。

模型偶尔会把 JSON 包在 ```json 代码块里、给数字加千分位或全角字符；这里统一清洗，
无法理解的字段记为 None 并加入 uncertain，由核对页标出。
"""

import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Optional


class RecognitionError(Exception):
    pass


_FULL_WIDTH = str.maketrans("０１２３４５６７８９．，－／：", "0123456789.,-/:")


def _text(value: Any, limit: int) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, (str, int, float)):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text or text.lower() in ("null", "none", "n/a", "无", "-", "/"):
        return None
    return text[:limit]


def parse_decimal(value: Any, places: int) -> Optional[str]:
    """把识别出的数字清洗成固定小数位的字符串；无法识别或不是正数/零时返回 None。"""

    if value is None or isinstance(value, bool):
        return None
    text = str(value).translate(_FULL_WIDTH)
    text = re.sub(r"[¥￥元,\s]", "", text)
    if not re.fullmatch(r"-?\d+(\.\d+)?", text):
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if number < 0 or number >= Decimal(10) ** 14:
        return None
    return str(number.quantize(Decimal(1).scaleb(-places)))


def parse_date(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.translate(_FULL_WIDTH).strip()
    match = re.match(r"^(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})", text)
    if not match:
        return None
    try:
        return date(int(match[1]), int(match[2]), int(match[3])).isoformat()
    except ValueError:
        return None


def extract_json(content: str) -> dict:
    text = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise RecognitionError("识别结果不是 JSON")
        text = text[start:end + 1]
    try:
        data = json.loads(text)
    except ValueError:
        raise RecognitionError("识别结果不是合法的 JSON")
    if not isinstance(data, dict):
        raise RecognitionError("识别结果不是 JSON 对象")
    return data


def _apply_discount(lines: list[dict], discount: Optional[str], total: Optional[str]) -> Optional[str]:
    """把没分到各行的整单优惠按金额比例摊进各行单价，进货成本按实付计。返回写进备注的说明。

    模型的算术不可靠，所以只让它报出优惠总额，分摊在这里做；无法分摊时各行保持原样，
    由核对页的「明细合计与单据合计不符」提醒人工调整。
    """

    if discount is None or Decimal(discount) == 0 or not lines:
        return None
    cent = Decimal("0.01")
    bases = []
    for line in lines:
        quantity = Decimal(line["quantity"]) if line["quantity"] else None
        if not quantity:
            return f"整单优惠 {discount} 元未能分摊到各行，请手动调整单价"
        if line["amount"]:
            bases.append(Decimal(line["amount"]))
        elif line["unit_price"]:
            bases.append((quantity * Decimal(line["unit_price"])).quantize(cent))
        else:
            return f"整单优惠 {discount} 元未能分摊到各行，请手动调整单价"
    subtotal = sum(bases)
    if total is not None and abs(subtotal - Decimal(total)) <= cent:
        return None  # 各行已经是实付价，优惠不能再扣一次
    if subtotal <= Decimal(discount):
        return f"整单优惠 {discount} 元未能分摊到各行，请手动调整单价"
    shares = [(Decimal(discount) * base / subtotal).quantize(cent) for base in bases]
    largest = bases.index(max(bases))  # 四舍五入的零头记到金额最大的一行，避免小额行被扣成负数
    shares[largest] += Decimal(discount) - sum(shares)
    for line, base, share in zip(lines, bases, shares):
        amount = base - share
        line["amount"] = str(amount)
        line["unit_price"] = str((amount / Decimal(line["quantity"])).quantize(Decimal("0.0001")))
    return f"整单优惠 {discount} 元已按金额比例分摊到各行单价"


def normalize(data: dict) -> dict:
    """返回清洗后的识别结果，字段与约定格式一致。"""

    reported = [item for item in data.get("uncertain") or [] if isinstance(item, str)]
    uncertain = set()
    supplier = data.get("supplier") if isinstance(data.get("supplier"), dict) else {}
    lines = []
    positions = {}  # 模型给出的行号 → 去掉空行后的行号
    raw_lines = data.get("lines") if isinstance(data.get("lines"), list) else []
    for raw_index, raw in enumerate(raw_lines):
        if not isinstance(raw, dict):
            continue
        index = len(lines)
        line = {
            "name": _text(raw.get("name"), 100), "spec": _text(raw.get("spec"), 100), "unit": _text(raw.get("unit"), 20),
            "quantity": parse_decimal(raw.get("quantity"), 3), "unit_price": parse_decimal(raw.get("unit_price"), 4),
            "amount": parse_decimal(raw.get("amount"), 2),
        }
        if not any(line.values()):
            continue
        for field in ("quantity", "unit_price", "amount"):
            if raw.get(field) not in (None, "") and line[field] is None:
                uncertain.add(f"lines[{index}].{field}")
        positions[raw_index] = index
        lines.append(line)
    for item in reported:
        match = re.match(r"^lines\[(\d+)\]\.(\w+)$", item)
        if not match:
            uncertain.add(item[:80])
        elif int(match[1]) in positions:
            uncertain.add(f"lines[{positions[int(match[1])]}].{match[2]}")
    business_date = parse_date(data.get("business_date"))
    if data.get("business_date") and business_date is None:
        uncertain.add("business_date")
    lines = lines[:200]
    total = parse_decimal(data.get("total_amount"), 2)
    discount = parse_decimal(data.get("discount"), 2)
    if data.get("discount") not in (None, "") and discount is None:
        uncertain.add("discount")
    note = _apply_discount(lines, discount, total)
    remark = "；".join(part for part in (note, _text(data.get("remark"), 500)) if part)[:500] or None
    return {
        "supplier": {
            "name": _text(supplier.get("name"), 200), "contact": _text(supplier.get("contact"), 50),
            "phone": _text(supplier.get("phone"), 50), "address": _text(supplier.get("address"), 500),
        },
        "document_no": _text(data.get("document_no"), 60),
        "business_date": business_date,
        "warehouse": _text(data.get("warehouse"), 100),
        "lines": lines,
        "total_amount": total,
        "discount": discount,
        "remark": remark,
        "uncertain": sorted(uncertain),
    }
