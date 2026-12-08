import asyncio
from types import SimpleNamespace
from uuid import uuid4

import app.agents.tools as tools
from app.modules.ops_plan.schemas import OpsPlanCreate, OpsPlanItemCreate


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


def _runtime(thread_id: str = "thread-1"):
    return SimpleNamespace(
        context=SimpleNamespace(user_id=7),
        config={"configurable": {"thread_id": thread_id}},
    )


class _SessionContext:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *args):
        return False


class _FakeOpsPlanService:
    calls = []

    def __init__(self, session):
        pass

    async def create_plan(self, user_id, data, *, idempotency_key=None):
        _FakeOpsPlanService.calls.append(
            {
                "user_id": user_id,
                "idempotency_key": idempotency_key,
            }
        )
        return uuid4()


class _FakeDocumentService:
    def __init__(self, session):
        pass

    async def get_document(self, doc_id):
        return object()


def _patch(monkeypatch, decision):
    _FakeOpsPlanService.calls = []
    monkeypatch.setattr(tools, "interrupt", lambda payload: decision)
    monkeypatch.setattr(tools, "AsyncSessionFactory", lambda: _SessionContext())
    monkeypatch.setattr(tools, "OpsPlanService", _FakeOpsPlanService)
    monkeypatch.setattr(tools, "DocumentService", _FakeDocumentService)


def test_approve_passes_thread_interrupt_id(monkeypatch):
    _patch(
        monkeypatch,
        {"action": "approve", "_interrupt_id": "i-1"},
    )

    asyncio.run(
        tools.save_ops_plan.coroutine(plan=_plan(), runtime=_runtime())
    )

    assert _FakeOpsPlanService.calls == [
        {"user_id": 7, "idempotency_key": "thread-1:i-1"}
    ]


def test_edit_passes_thread_interrupt_id(monkeypatch):
    edited = _plan()
    _patch(
        monkeypatch,
        {
            "action": "edit",
            "plan": edited.model_dump(mode="json"),
            "_interrupt_id": "i-2",
        },
    )

    asyncio.run(
        tools.save_ops_plan.coroutine(plan=_plan(), runtime=_runtime("thread-2"))
    )

    assert _FakeOpsPlanService.calls == [
        {"user_id": 7, "idempotency_key": "thread-2:i-2"}
    ]


def test_reject_does_not_touch_plan_storage(monkeypatch):
    _patch(
        monkeypatch,
        {"action": "reject", "reject_reason": "暂不保存", "_interrupt_id": "i-3"},
    )

    result = asyncio.run(
        tools.save_ops_plan.coroutine(plan=_plan(), runtime=_runtime())
    )

    assert "用户取消保存运维方案" in result["message"]
    assert _FakeOpsPlanService.calls == []


def test_approve_without_interrupt_id_keeps_key_empty(monkeypatch):
    _patch(monkeypatch, {"action": "approve"})

    asyncio.run(
        tools.save_ops_plan.coroutine(plan=_plan(), runtime=_runtime())
    )

    assert _FakeOpsPlanService.calls == [
        {"user_id": 7, "idempotency_key": None}
    ]
