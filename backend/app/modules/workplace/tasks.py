from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.modules.workplace.models import PersonalTask


def task_data(task: PersonalTask) -> dict:
    return {"id": str(task.id), "title": task.title, "completed": task.completed}


class TaskList:
    def __init__(self, session: AsyncSession, owner_id: int) -> None:
        self.session = session
        self.owner_id = owner_id

    async def list_tasks(self) -> list[dict]:
        query = select(PersonalTask).where(PersonalTask.owner_id == self.owner_id).order_by(
            PersonalTask.created_at.desc(), PersonalTask.id.desc(),
        )
        return [task_data(task) for task in await self.session.scalars(query)]

    async def create(self, task_id: UUID, title: str) -> dict:
        # A retry after a lost response must keep the original task and its status.
        await self.session.execute(insert(PersonalTask).values(
            owner_id=self.owner_id, id=task_id, title=title,
        ).on_conflict_do_nothing(index_elements=["owner_id", "id"]))
        task = await self.session.get(PersonalTask, (self.owner_id, task_id), with_for_update=True)
        if task is None or task.title != title:
            raise CustomException(msg="待办已变更，请刷新后重试", code=409, status_code=409)
        return task_data(task)

    async def set_completed(self, task_id: UUID, completed: bool) -> None:
        result = await self.session.execute(update(PersonalTask).where(
            PersonalTask.owner_id == self.owner_id, PersonalTask.id == task_id,
        ).values(completed=completed))
        if not result.rowcount:
            raise CustomException(msg="待办不存在", code=404, status_code=404)

    async def remove(self, task_id: UUID) -> None:
        await self.session.execute(delete(PersonalTask).where(
            PersonalTask.owner_id == self.owner_id, PersonalTask.id == task_id,
        ))
