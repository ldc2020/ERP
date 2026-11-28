from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.core.dependencies import AuthPermission
from app.modules.workplace.assignments import router as assignment_router
from app.modules.workplace.tasks import TaskList
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


router = APIRouter(tags=["个人待办"])
router.include_router(assignment_router)


class TaskInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=160)


class TaskStatus(BaseModel):
    completed: bool


def current_tasks(auth: Auth = Depends(AuthPermission(["dashboard:workplace:query"]))) -> TaskList:
    return TaskList(auth.session, auth.user.id)


@router.get("/tasks")
async def list_tasks(tasks: TaskList = Depends(current_tasks)) -> SuccessResponse:
    return SuccessResponse(await tasks.list_tasks())


@router.put("/tasks/{task_id}")
async def create_task(task_id: UUID, data: TaskInput, tasks: TaskList = Depends(current_tasks)) -> SuccessResponse:
    return SuccessResponse(await tasks.create(task_id, data.title))


@router.patch("/tasks/{task_id}")
async def update_task(task_id: UUID, data: TaskStatus, tasks: TaskList = Depends(current_tasks)) -> SuccessResponse:
    await tasks.set_completed(task_id, data.completed)
    return SuccessResponse()


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: UUID, tasks: TaskList = Depends(current_tasks)) -> SuccessResponse:
    await tasks.remove(task_id)
    return SuccessResponse()
