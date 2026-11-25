"""Personal task persistence tests. Install aiosqlite to run locally."""
from importlib.util import find_spec
from unittest import IsolatedAsyncioTestCase, skipUnless
from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import CustomException
from app.models.system import UserModel  # Register the owner foreign key target.
from app.modules.workplace.models import PersonalTask
from app.modules.workplace.tasks import TaskList


@skipUnless(find_spec("aiosqlite"), "Requires aiosqlite for the in-memory database")
class TaskListTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite://")
        self.sessions = async_sessionmaker(self.engine)
        async with self.engine.begin() as connection:
            await connection.run_sync(PersonalTask.__table__.create)

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()

    async def test_persist_complete_retry_and_reopen(self) -> None:
        task_id = uuid4()
        async with self.sessions.begin() as session:
            tasks = TaskList(session, 1)
            await tasks.create(task_id, "提交申请")
            await tasks.set_completed(task_id, True)

        async with self.sessions.begin() as session:
            tasks = TaskList(session, 1)
            saved = await tasks.create(task_id, "提交申请")
            self.assertTrue(saved["completed"])
            self.assertEqual(await tasks.list_tasks(), [saved])
            await tasks.set_completed(task_id, False)
            self.assertFalse((await tasks.list_tasks())[0]["completed"])
            await tasks.remove(task_id)
            self.assertEqual(await tasks.list_tasks(), [])

    async def test_owner_isolation(self) -> None:
        task_id = uuid4()
        async with self.sessions.begin() as session:
            alice, bob = TaskList(session, 1), TaskList(session, 2)
            await alice.create(task_id, "自己的待办")
            self.assertEqual(await bob.list_tasks(), [])
            with self.assertRaises(CustomException) as missing:
                await bob.set_completed(task_id, True)
            self.assertEqual(missing.exception.status_code, 404)
            await bob.create(task_id, "另一个账号的待办")
            await bob.remove(task_id)
            self.assertEqual((await alice.list_tasks())[0]["title"], "自己的待办")
