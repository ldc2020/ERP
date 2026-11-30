from sqlalchemy import (
    BIGINT, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, String, Text, func,
)

from app.models.base import Model


class _Audit:
    available = Column(Boolean, nullable=False, default=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class NumberSequence(Model):
    """各类编号和单号的递增计数。"""

    __tablename__ = "trade_number_sequence"

    prefix = Column(String(16), primary_key=True)
    period = Column(String(8), primary_key=True, default="")
    last_value = Column(Integer, nullable=False)


class Unit(_Audit, Model):
    __tablename__ = "trade_unit"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    name = Column(String(20), nullable=False, unique=True)


class Goods(_Audit, Model):
    __tablename__ = "trade_goods"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    code = Column(String(40), nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    spec = Column(String(100), nullable=True)
    unit_id = Column(BIGINT, ForeignKey("trade_unit.id", ondelete="RESTRICT"), nullable=False, index=True)


class Partner(_Audit, Model):
    """往来单位。同一单位可以同时是客户和供应商。"""

    __tablename__ = "trade_partner"
    __table_args__ = (CheckConstraint("is_customer OR is_supplier", name="trade_partner_has_role"),)

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    code = Column(String(40), nullable=False, unique=True)
    name = Column(String(200), nullable=False)
    is_customer = Column(Boolean, nullable=False, default=False)
    is_supplier = Column(Boolean, nullable=False, default=False)
    contact = Column(String(50), nullable=True)
    phone = Column(String(50), nullable=True)
    address = Column(String(500), nullable=True)


class Warehouse(_Audit, Model):
    __tablename__ = "trade_warehouse"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    code = Column(String(40), nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    address = Column(String(500), nullable=True)
