"""核对页的必填规则。前端 web/src/modules/intake/validation.js 按同样的规则实时标红，
生成收货单时后端再校验一次。"""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Optional

from app.modules.intake.matching import unit_key


def _decimal(value, places: int, positive: bool) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    if not number.is_finite() or number < 0 or (positive and number == 0):
        return None
    if number != number.quantize(Decimal(1).scaleb(-places)) or number >= Decimal(10) ** 12:
        return None
    return number


def draft_issues(
    draft: dict, *, confirm: bool, show_price: bool, can_create_master: bool,
    partners: dict, goods: dict, units: dict, warehouses: dict,
) -> list[dict]:
    """返回 [{path, message}]；partners/goods/units/warehouses 是可用资料，按 id 索引。"""

    issues = []

    def add(path, message):
        issues.append({"path": path, "message": message})

    partner = draft.get("partner") or {}
    mode = partner.get("mode")
    if mode == "existing":
        record = partners.get(partner.get("id"))
        if record is None:
            add("partner", "请选择供应商")
        elif not record.is_supplier and not partner.get("make_supplier"):
            add("partner", f"{record.name} 不是供应商")
        elif not record.is_supplier and not can_create_master:
            add("partner", f"{record.name} 目前只是客户，设为供应商需要「识别时新建商品与供应商」权限")
    elif mode == "new":
        if not ((partner.get("new") or {}).get("name") or "").strip():
            add("partner.new.name", "请填写新供应商名称")
        elif not can_create_master:
            add("partner", "新建供应商需要「识别时新建商品与供应商」权限，请改选已有供应商")
    else:
        add("partner", "请选择或新建供应商")

    if draft.get("warehouse_id") not in warehouses:
        add("warehouse_id", "请选择仓库")
    try:
        date.fromisoformat(str(draft.get("business_date") or ""))
    except ValueError:
        add("business_date", "请填写单据日期")

    lines = draft.get("lines") or []
    if not lines:
        add("lines", "至少需要一行商品")
    for index, line in enumerate(lines):
        prefix = f"lines[{index}]"
        label = f"第 {index + 1} 行"
        item = line.get("goods") or {}
        selected = None
        if item.get("mode") == "existing":
            selected = goods.get(item.get("id"))
            if selected is None:
                add(f"{prefix}.goods", f"{label}请选择商品")
        elif item.get("mode") == "new":
            new = item.get("new") or {}
            if not (new.get("name") or "").strip():
                add(f"{prefix}.goods.new.name", f"{label}请填写新商品名称")
            if new.get("unit_id") not in units and not (new.get("unit_name") or "").strip():
                add(f"{prefix}.goods.new.unit", f"{label}请填写新商品的计量单位")
            if not can_create_master:
                add(f"{prefix}.goods", f"{label}新建商品需要「识别时新建商品与供应商」权限，请改选已有商品")
        else:
            add(f"{prefix}.goods", f"{label}请选择或新建商品")
        if _decimal(line.get("quantity"), 3, positive=True) is None:
            add(f"{prefix}.quantity", f"{label}请填写大于 0 的数量（最多三位小数）")
        recognized_unit = line.get("recognized_unit")
        if selected is not None and recognized_unit and not line.get("unit_confirmed"):
            base = units.get(selected.unit_id)
            if base is not None and unit_key(base.name) != unit_key(recognized_unit):
                add(f"{prefix}.unit", f"{label}单据单位「{recognized_unit}」与商品基础单位「{base.name}」不同，请确认数量已按「{base.name}」填写")
        price = line.get("unit_price")
        if show_price and price not in (None, "") and _decimal(price, 4, positive=False) is None:
            add(f"{prefix}.unit_price", f"{label}单价格式不正确（最多四位小数）")
        if confirm and show_price and price in (None, ""):
            add(f"{prefix}.unit_price", f"{label}直接入库前需要填写单价")
    if confirm and not show_price:
        add("confirm", "没有查看及录入采购价格的权限，不能直接入库，请生成收货单后由采购员补全单价")
    return issues
