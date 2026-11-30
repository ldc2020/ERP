from sqlalchemy import (
    BIGINT, CheckConstraint, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func,
)

from app.models.base import Model


class Balance(Model):
    """分仓结存：每个仓库每种商品一行，按商品基础单位记数。"""

    __tablename__ = "inventory_balance"
    __table_args__ = (CheckConstraint("quantity >= 0", name="inventory_balance_not_negative"),)

    warehouse_id = Column(BIGINT, ForeignKey("trade_warehouse.id", ondelete="RESTRICT"), primary_key=True)
    goods_id = Column(BIGINT, ForeignKey("trade_goods.id", ondelete="RESTRICT"), primary_key=True, index=True)
    quantity = Column(Numeric(18, 3), nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class Ledger(Model):
    """库存流水：每张已确认单据的每一行写一条，数量入库为正、出库为负。"""

    __tablename__ = "inventory_ledger"
    __table_args__ = (
        CheckConstraint("quantity <> 0", name="inventory_ledger_nonzero"),
        Index("inventory_ledger_stock", "warehouse_id", "goods_id", "id"),
        Index("inventory_ledger_source", "source_type", "source_id"),
    )

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    warehouse_id = Column(BIGINT, ForeignKey("trade_warehouse.id", ondelete="RESTRICT"), nullable=False)
    goods_id = Column(BIGINT, ForeignKey("trade_goods.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity = Column(Numeric(18, 3), nullable=False)
    balance_after = Column(Numeric(18, 3), nullable=False)
    source_type = Column(String(32), nullable=False)
    source_id = Column(BIGINT, nullable=False)
    source_no = Column(String(40), nullable=False, index=True)
    source_line_id = Column(BIGINT, nullable=True)
    operator_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Opening(Model):
    """期初库存单：从旧账切换时按仓库登记现有库存。"""

    __tablename__ = "inventory_opening"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    no = Column(String(40), nullable=False, unique=True)
    warehouse_id = Column(BIGINT, ForeignKey("trade_warehouse.id", ondelete="RESTRICT"), nullable=False, index=True)
    cutover_date = Column(Date, nullable=False)
    source = Column(String(200), nullable=False)
    status = Column(String(16), nullable=False, default="draft")
    description = Column(Text, nullable=True)
    creator_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    confirmed_by = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)


class OpeningLine(Model):
    __tablename__ = "inventory_opening_line"
    __table_args__ = (CheckConstraint("quantity > 0", name="inventory_opening_line_positive"),)

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    opening_id = Column(BIGINT, ForeignKey("inventory_opening.id", ondelete="CASCADE"), nullable=False, index=True)
    line_no = Column(Integer, nullable=False)
    goods_id = Column(BIGINT, ForeignKey("trade_goods.id", ondelete="RESTRICT"), nullable=False)
    goods_code = Column(String(40), nullable=False)
    goods_name = Column(String(100), nullable=False)
    goods_spec = Column(String(100), nullable=True)
    unit_id = Column(BIGINT, nullable=False)
    unit_name = Column(String(20), nullable=False)
    quantity = Column(Numeric(18, 3), nullable=False)


class OpeningMark(Model):
    """同一仓库的同一商品只能结转一次期初库存。"""

    __tablename__ = "inventory_opening_mark"

    warehouse_id = Column(BIGINT, ForeignKey("trade_warehouse.id", ondelete="RESTRICT"), primary_key=True)
    goods_id = Column(BIGINT, ForeignKey("trade_goods.id", ondelete="RESTRICT"), primary_key=True)
    opening_id = Column(BIGINT, ForeignKey("inventory_opening.id", ondelete="RESTRICT"), nullable=False)
