from sqlalchemy import BIGINT, Column, Date, DateTime, ForeignKey, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB

from app.models.base import Model


class IntakeJob(Model):
    """一次智能进货：上传的单据照片、模型识别结果、核对中的草稿和最终生成的收货单。"""

    __tablename__ = "intake_job"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    no = Column(String(40), nullable=False, unique=True)
    status = Column(String(16), nullable=False, server_default=text("'recognizing'"), index=True)
    creator_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True, index=True)
    model = Column(String(100), nullable=True)
    attempts = Column(Integer, nullable=False, server_default=text("0"))
    latency_ms = Column(Integer, nullable=True)
    tokens = Column(Integer, nullable=True)
    raw_output = Column(Text, nullable=True)
    recognized = Column(JSONB, nullable=True)
    draft = Column(JSONB, nullable=True)
    error = Column(String(500), nullable=True)
    receipt_id = Column(BIGINT, ForeignKey("purchase_receipt.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    recognized_at = Column(DateTime(timezone=True), nullable=True)


class IntakeImage(Model):
    """单据照片存放在后端数据卷，只能经鉴权接口读取。"""

    __tablename__ = "intake_image"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    job_id = Column(BIGINT, ForeignKey("intake_job.id", ondelete="CASCADE"), nullable=False, index=True)
    page_no = Column(Integer, nullable=False)
    path = Column(String(300), nullable=False)
    size = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class IntakeUsage(Model):
    """每天发起识别的次数，用于每日上限。"""

    __tablename__ = "intake_usage"

    day = Column(Date, primary_key=True)
    count = Column(Integer, nullable=False)
