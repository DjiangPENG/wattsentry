import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.modules.ops_plan.schemas import OpsPlanCreate, OpsPlanItemCreate
from app.modules.ops_plan.service import OpsPlanService


def _plan() -> OpsPlanCreate:
    return OpsPlanCreate(
        plan_name="PCS 过温处置",
        items=[
            OpsPlanItemCreate(
                doc_id=1,
                doc_name="设备手册",
                doc_type="manual",
            )
        ],
    )


class _Session:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


class _Repository:
    def __init__(self, existing=None, fail_create=False):
        self.existing = existing
        self.fail_create = fail_create
        self.find_calls = 0
        self.create_calls = 0
        self.created_keys = []
        self.plan_id = uuid4()

    async def find_by_idempotency_key(self, key):
        self.find_calls += 1
        return self.existing

    async def create(self, user_id, data, idempotency_key=None):
        self.create_calls += 1
        self.created_keys.append(idempotency_key)
        if self.fail_create:
            raise IntegrityError("INSERT", {}, Exception("duplicate key"))
        return SimpleNamespace(id=self.plan_id)


def test_create_plan_returns_existing_for_same_key():
    existing = SimpleNamespace(id=uuid4())
    session = _Session()
    service = OpsPlanService(session)
    repository = _Repository(existing=existing)
    service.repository = repository

    result = asyncio.run(
        service.create_plan(1, _plan(), idempotency_key="thread-1:i-1")
    )

    assert result == existing.id
    assert repository.create_calls == 0
    assert session.commits == 0


def test_create_plan_without_key_skips_lookup():
    session = _Session()
    service = OpsPlanService(session)
    repository = _Repository()
    service.repository = repository

    result = asyncio.run(service.create_plan(1, _plan()))

    assert result == repository.plan_id
    assert repository.find_calls == 0
    assert repository.created_keys == [None]
    assert session.commits == 1


def test_create_plan_passes_key_and_commits():
    session = _Session()
    service = OpsPlanService(session)
    repository = _Repository()
    service.repository = repository

    result = asyncio.run(
        service.create_plan(1, _plan(), idempotency_key="thread-1:i-2")
    )

    assert result == repository.plan_id
    assert repository.created_keys == ["thread-1:i-2"]
    assert session.commits == 1


def test_create_plan_recovers_from_unique_conflict():
    winner = SimpleNamespace(id=uuid4())

    class _RaceRepository(_Repository):
        def __init__(self):
            super().__init__(fail_create=True)
            self.existing = None

        async def find_by_idempotency_key(self, key):
            self.find_calls += 1
            return None if self.find_calls == 1 else winner

    session = _Session()
    service = OpsPlanService(session)
    repository = _RaceRepository()
    service.repository = repository

    result = asyncio.run(
        service.create_plan(1, _plan(), idempotency_key="thread-1:i-3")
    )

    assert result == winner.id
    assert session.rollbacks == 1
    assert session.commits == 0


def test_create_plan_reraises_conflict_without_key():
    session = _Session()
    service = OpsPlanService(session)
    service.repository = _Repository(fail_create=True)

    with pytest.raises(IntegrityError):
        asyncio.run(service.create_plan(1, _plan()))

    assert session.rollbacks == 1
