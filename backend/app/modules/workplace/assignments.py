from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.dependencies import AuthPermission
from app.core.exceptions import CustomException
from app.models.system import UserModel
from app.modules.workplace.models import Assignment
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


router = APIRouter(prefix="/assignments", tags=["任务分配"])
workplace_access = AuthPermission(["dashboard:workplace:query"])


class AssignmentInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=160)
    assignee_id: int = Field(gt=0)
    due_date: date | None = None


class StatusInput(BaseModel):
    status: Literal["pending", "active", "done"]


@router.get("")
async def list_assignments(
    view: Literal["received", "sent"] = "received", auth: Auth = Depends(workplace_access),
) -> SuccessResponse:
    owner, peer = Assignment.assignee_id, Assignment.sender_id
    if view == "sent":
        owner, peer = peer, owner
    rows = await auth.session.execute(select(
        Assignment.id, Assignment.title, Assignment.due_date, Assignment.status,
        func.coalesce(func.nullif(UserModel.name, ""), UserModel.username).label("peer"),
    ).join(UserModel, UserModel.id == peer).where(owner == auth.user.id).order_by(
        Assignment.due_date.asc().nulls_last(), Assignment.created_at.desc(), Assignment.id,
    ))
    return SuccessResponse([{
        **row, "id": str(row["id"]), "due_date": row["due_date"].isoformat() if row["due_date"] else None,
    } for row in rows.mappings()])


@router.put("/{task_id}")
async def assign_task(
    task_id: UUID, data: AssignmentInput, auth: Auth = Depends(workplace_access),
) -> SuccessResponse:
    recipient = await auth.session.scalar(select(UserModel.id).where(
        UserModel.id == data.assignee_id, UserModel.available.is_(True),
    ).with_for_update(read=True))
    if recipient is None:
        raise CustomException(msg="负责人不存在或已停用", code=400, status_code=400)
    values = data.model_dump()
    await auth.session.execute(insert(Assignment).values(
        id=task_id, sender_id=auth.user.id, **values,
    ).on_conflict_do_nothing(index_elements=["id"]))
    saved = await auth.session.get(Assignment, task_id)
    if saved.sender_id != auth.user.id or any(getattr(saved, key) != val for key, val in values.items()):
        raise CustomException(msg="任务编号冲突，请重新创建", code=409, status_code=409)
    return SuccessResponse()


@router.patch("/{task_id}")
async def change_status(
    task_id: UUID, data: StatusInput, auth: Auth = Depends(workplace_access),
) -> SuccessResponse:
    result = await auth.session.execute(update(Assignment).where(
        Assignment.id == task_id, Assignment.assignee_id == auth.user.id,
    ).values(status=data.status))
    if not result.rowcount:
        raise CustomException(msg="未找到分配给你的任务", code=404, status_code=404)
    return SuccessResponse()
