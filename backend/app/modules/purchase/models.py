from sqlalchemy import (
    BIGINT, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func,
)

from app.models.base import Model


class Receipt(Model):
    """采购收货单：采购员录草稿，仓管确认后入库。"""

    __tablename__ = "purchase_receipt"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    no = Column(String(40), nullable=False, unique=True)
    partner_id = Column(BIGINT, ForeignKey("trade_partner.id", ondelete="RESTRICT"), nullable=False, index=True)
    warehouse_id = Column(BIGINT, ForeignKey("trade_warehouse.id", ondelete="RESTRICT"), nullable=False, index=True)
    business_date = Column(Date, nullable=False)
    status = Column(String(16), nullable=False, default="draft", index=True)
    description = Column(Text, nullable=True)
    total_amount = Column(Numeric(16, 2), nullable=True)  # 有未定价的行时为空
    creator_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    confirmed_by = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversal_reason = Column(String(200), nullable=True)


class ReceiptLine(Model):
    """单据行保存交易时的品名、规格、单位和价格，商品资料改名后仍可复核原单。"""

    __tablename__ = "purchase_receipt_line"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="purchase_receipt_line_positive"),
        CheckConstraint("unit_price IS NULL OR unit_price >= 0", name="purchase_receipt_line_price"),
    )

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    receipt_id = Column(BIGINT, ForeignKey("purchase_receipt.id", ondelete="CASCADE"), nullable=False, index=True)
    line_no = Column(Integer, nullable=False)
    goods_id = Column(BIGINT, ForeignKey("trade_goods.id", ondelete="RESTRICT"), nullable=False, index=True)
    goods_code = Column(String(40), nullable=False)
    goods_name = Column(String(100), nullable=False)
    goods_spec = Column(String(100), nullable=True)
    unit_id = Column(BIGINT, nullable=False)
    unit_name = Column(String(20), nullable=False)
    quantity = Column(Numeric(18, 3), nullable=False)
    unit_price = Column(Numeric(18, 4), nullable=True)
    amount = Column(Numeric(16, 2), nullable=True)
