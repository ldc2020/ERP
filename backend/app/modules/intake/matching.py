"""把识别结果与本实例的基础资料对上，生成核对页使用的草稿。

草稿结构（前端核对页可以修改后提交）：
  partner: {mode: existing|new|None, id, new: {name, contact, phone, address}, recognized, level, hint, make_supplier}
  warehouse_id, warehouse_level, warehouse_hint
  business_date, date_level
  document_no, description
  lines: [{key, goods: {mode, id, new: {name, spec, unit_id, unit_name}, candidates, recognized},
           quantity, unit_price, unit_confirmed, recognized_unit, recognized_amount, warnings, uncertain}]
  recognized_total, warnings
level 为 warn 的字段在页面上标黄提示核对；必填缺失由 validation 规则标红。
"""

import re
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.basedata.models import Goods, Partner, Unit, Warehouse


UNIT_ALIASES = [
    {"kg", "公斤", "千克"}, {"t", "吨", "噸", "ton"}, {"g", "克"}, {"m", "米"}, {"l", "升"},
    {"pcs", "pc", "件"}, {"个", "只"}, {"箱", "ctn"},
]
_FULL = str.maketrans("（）［］【】　", "()[][] ")
_SUFFIX = re.compile(r"(股份有限公司|有限责任公司|有限公司|公司|厂|商行|经营部)$")


def _plain(text: Optional[str]) -> str:
    return re.sub(r"\s+", "", (text or "").translate(_FULL)).lower()


def company_key(name: Optional[str]) -> str:
    return _SUFFIX.sub("", _plain(name))


def unit_key(name: Optional[str]) -> str:
    plain = _plain(name)
    for group in UNIT_ALIASES:
        if plain in group:
            return sorted(group)[0]
    return plain


def _amount_warning(quantity: Optional[str], price: Optional[str], amount: Optional[str]) -> Optional[str]:
    if not (quantity and price and amount):
        return None
    expected = (Decimal(quantity) * Decimal(price)).quantize(Decimal("0.01"))
    if abs(expected - Decimal(amount)) > Decimal("0.01"):
        return f"数量 × 单价 = {expected}，与单据金额 {amount} 不符"
    return None


async def build_draft(session: AsyncSession, recognized: dict, last_warehouse_id: Optional[int] = None) -> dict:
    partners = list(await session.scalars(select(Partner).where(Partner.available.is_(True))))
    goods_list = list(await session.scalars(select(Goods).where(Goods.available.is_(True))))
    units = {unit.id: unit for unit in await session.scalars(select(Unit))}
    warehouses = list(await session.scalars(select(Warehouse).where(Warehouse.available.is_(True))))
    uncertain = set(recognized.get("uncertain") or [])

    # 供应商
    supplier = recognized.get("supplier") or {}
    name = supplier.get("name")
    partner = {"mode": None, "id": None, "new": dict(supplier), "recognized": name, "level": None, "hint": None,
               "make_supplier": False}
    if name:
        exact = [item for item in partners if _plain(item.name) == _plain(name)]
        loose = [item for item in partners if company_key(item.name) and company_key(item.name) == company_key(name)]
        found = exact or loose
        suppliers = [item for item in found if item.is_supplier]
        if suppliers:
            partner.update(mode="existing", id=suppliers[0].id)
            if not exact or len(suppliers) > 1:
                partner.update(level="warn", hint=f"识别为「{name}」，已对应到相近的供应商，请核对")
        elif found:
            partner.update(mode="existing", id=found[0].id, make_supplier=True, level="warn",
                           hint=f"「{found[0].name}」目前只是客户，生成收货单时将同时设为供应商")
        else:
            partner.update(mode="new", hint="资料中没有这个供应商，将按识别内容新建")
    if "supplier.name" in uncertain:
        partner["level"] = "warn"

    # 仓库：识别到的名称 → 只有一个仓库 → 上次用的仓库
    warehouse_id, warehouse_level, warehouse_hint = None, None, None
    wanted = recognized.get("warehouse")
    matched = [item for item in warehouses if wanted and _plain(item.name) == _plain(wanted)]
    if matched:
        warehouse_id = matched[0].id
    elif len(warehouses) == 1:
        warehouse_id = warehouses[0].id
        if wanted:
            warehouse_level, warehouse_hint = "warn", f"单据上写的是「{wanted}」，已选唯一的仓库"
    elif last_warehouse_id and any(item.id == last_warehouse_id for item in warehouses):
        warehouse_id, warehouse_level, warehouse_hint = last_warehouse_id, "warn", "已选上次使用的仓库，请核对"

    business_date = recognized.get("business_date")
    date_level = "warn" if not business_date or "business_date" in uncertain else None

    lines = []
    for index, line in enumerate(recognized.get("lines") or []):
        name, spec, unit = line.get("name"), line.get("spec"), line.get("unit")
        goods = {"mode": None, "id": None, "candidates": [], "recognized": {"name": name, "spec": spec, "unit": unit},
                 "new": {"name": name, "spec": spec, "unit_id": None, "unit_name": unit}}
        warnings = []
        if unit:
            same_unit = [item for item in units.values() if unit_key(item.name) == unit_key(unit) and item.available]
            if same_unit:
                goods["new"].update(unit_id=same_unit[0].id, unit_name=same_unit[0].name)
        if name:
            by_name = [item for item in goods_list if _plain(item.name) == _plain(name)]
            exact = [item for item in by_name if _plain(item.spec) == _plain(spec)]
            if len(exact) == 1:
                goods.update(mode="existing", id=exact[0].id)
            elif len(exact) > 1 or len(by_name) > 1:
                goods["candidates"] = [item.id for item in (exact or by_name)]
                warnings.append("资料中有多个同名商品，请选择")
            elif len(by_name) == 1:
                goods.update(mode="existing", id=by_name[0].id)
                warnings.append(f"规格不同（资料：{by_name[0].spec or '无'}，单据：{spec or '无'}），请核对是否同一商品")
            else:
                goods["mode"] = "new"
        selected = next((item for item in goods_list if item.id == goods["id"]), None)
        if selected is not None and unit and unit_key(units[selected.unit_id].name) != unit_key(unit):
            warnings.append(f"单据单位「{unit}」与商品基础单位「{units[selected.unit_id].name}」不同")
        amount_warning = _amount_warning(line.get("quantity"), line.get("unit_price"), line.get("amount"))
        if amount_warning:
            warnings.append(amount_warning)
        line_uncertain = sorted(item.split(".", 1)[1] for item in uncertain if item.startswith(f"lines[{index}]."))
        lines.append({
            "key": f"l{index + 1}", "goods": goods, "quantity": line.get("quantity"), "unit_price": line.get("unit_price"),
            "unit_confirmed": False, "recognized_unit": unit, "recognized_amount": line.get("amount"),
            "warnings": warnings, "uncertain": line_uncertain,
        })

    warnings = []
    total = recognized.get("total_amount")
    if total and lines and all(line["quantity"] and line["unit_price"] for line in lines):
        computed = sum((Decimal(line["quantity"]) * Decimal(line["unit_price"])).quantize(Decimal("0.01")) for line in lines)
        if abs(computed - Decimal(total)) > Decimal("0.01"):
            warnings.append(f"明细合计 {computed} 与单据合计 {total} 不符")
    if not lines:
        warnings.append("没有识别到商品行，请手动添加")

    description = "；".join(part for part in (
        f"供货单号 {recognized['document_no']}" if recognized.get("document_no") else None, recognized.get("remark"),
    ) if part) or None
    return {
        "partner": partner, "warehouse_id": warehouse_id, "warehouse_level": warehouse_level,
        "warehouse_hint": warehouse_hint, "business_date": business_date or date.today().isoformat(),
        "date_level": date_level, "document_no": recognized.get("document_no"), "description": description,
        "lines": lines, "recognized_total": total, "warnings": warnings,
    }


def blank_draft(last_warehouse_id: Optional[int] = None) -> dict:
    return {
        "partner": {"mode": None, "id": None, "new": {"name": None, "contact": None, "phone": None, "address": None},
                    "recognized": None, "level": None, "hint": None, "make_supplier": False},
        "warehouse_id": last_warehouse_id, "warehouse_level": None, "warehouse_hint": None,
        "business_date": date.today().isoformat(), "date_level": None, "document_no": None, "description": None,
        "lines": [], "recognized_total": None, "warnings": [],
    }
