"""Exercise the assignment API with an isolated database and three employee identities."""
from types import SimpleNamespace
from collections.abc import AsyncIterator
from importlib.util import find_spec
from unittest import IsolatedAsyncioTestCase, skipUnless
from uuid import uuid4

from fastapi import FastAPI, Header
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.init_app import register_exceptions
from app.models.system import UserModel
from app.modules.workplace.assignments import workplace_access
from app.modules.workplace.models import Assignment
from app.modules.workplace.router import router


@skipUnless(find_spec("aiosqlite") and find_spec("httpx"), "Requires aiosqlite and httpx")
class AssignmentApiTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        from httpx import ASGITransport, AsyncClient

        self.engine = create_async_engine("sqlite+aiosqlite://")
        sessions = async_sessionmaker(self.engine)
        async with self.engine.begin() as conn:
            await conn.run_sync(UserModel.__table__.create)
            await conn.run_sync(Assignment.__table__.create)
            await conn.execute(insert(UserModel.__table__), [
                dict(id=i, username=f"user{i}", name=f"员工{i}", password="unused", dept_id=1, available=i != 4)
                for i in range(1, 5)
            ])

        async def employee(employee_id: int = Header()) -> AsyncIterator[SimpleNamespace]:
            async with sessions.begin() as session:
                yield SimpleNamespace(session=session, user=SimpleNamespace(id=employee_id))

        app = FastAPI()
        register_exceptions(app)
        app.include_router(router, prefix="/api/workplace")
        app.dependency_overrides[workplace_access] = employee
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/workplace/")

    async def asyncTearDown(self) -> None:
        await self.client.aclose()
        await self.engine.dispose()

    async def test_assignment_visibility_progress_and_retry(self) -> None:
        path = f"assignments/{uuid4()}"
        body = {"title": "核对库存", "assignee_id": 2, "due_date": "2026-12-01"}
        sender, recipient, outsider = ({"employee-id": str(i)} for i in (1, 2, 3))
        self.assertEqual((await self.client.put(path, headers=sender, json=body)).status_code, 200)
        received = (await self.client.get("assignments", headers=recipient)).json()["data"]
        self.assertEqual((received[0]["peer"], received[0]["due_date"]), ("员工1", body["due_date"]))
        status = {"status": "done"}
        for employee in (outsider, sender):
            self.assertEqual((await self.client.patch(path, headers=employee, json=status)).status_code, 404)
        for view in ("received", "sent"):
            result = await self.client.get("assignments", params={"view": view}, headers=outsider)
            self.assertEqual(result.json()["data"], [])
        self.assertEqual((await self.client.patch(path, headers=recipient, json=status)).status_code, 200)
        self.assertEqual((await self.client.put(path, headers=sender, json=body)).status_code, 200)
        sent = (await self.client.get("assignments?view=sent", headers=sender)).json()["data"]
        self.assertEqual([(t["peer"], t["status"]) for t in sent], [("员工2", "done")])
        disabled = await self.client.put(path, headers=sender, json={**body, "assignee_id": 4})
        self.assertEqual(disabled.status_code, 400)
