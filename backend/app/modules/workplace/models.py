from sqlalchemy import BIGINT, Boolean, Column, Date, DateTime, ForeignKey, String, Uuid, func

from app.models.base import Model


class PersonalTask(Model):
    __tablename__ = "workplace_personal_task"

    owner_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), primary_key=True)
    id = Column(Uuid, primary_key=True)
    title = Column(String(160), nullable=False)
    completed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Assignment(Model):
    __tablename__ = "workplace_assignment"

    id = Column(Uuid, primary_key=True)
    sender_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), nullable=False, index=True)
    assignee_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    due_date = Column(Date)
    status = Column(String(16), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
