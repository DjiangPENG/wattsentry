import asyncio
from types import SimpleNamespace
from uuid import uuid4

from app.modules.chat_thread.service import ChatThreadService


class _Repository:
    async def find_owned(self, thread_id, user_id):
        return object()


class _Agent:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    async def aget_state(self, config):
        return self.snapshot


def _interrupt(interrupt_id: str, kind: str):
    return SimpleNamespace(id=interrupt_id, value={"kind": kind})


def _snapshot(*, interrupts=None, tasks=None):
    return SimpleNamespace(
        values={
            "messages": [],
            "additional_info": {},
            "trace_info": {},
        },
        interrupts=interrupts or [],
        tasks=tasks or [],
    )


def test_history_aggregates_all_task_interrupts_without_duplicates():
    snapshot = _snapshot(
        interrupts=[_interrupt("i-1", "clarify")],
        tasks=[
            SimpleNamespace(interrupts=[_interrupt("i-1", "clarify")]),
            SimpleNamespace(interrupts=[_interrupt("i-2", "plan")]),
        ],
    )
    service = ChatThreadService(object(), _Agent(snapshot))
    service.repository = _Repository()

    history = asyncio.run(service.get_chat_history(uuid4(), 1))

    assert history.interrupt == [
        {"id": "i-1", "value": {"kind": "clarify"}},
        {"id": "i-2", "value": {"kind": "plan"}},
    ]


def test_history_returns_none_without_pending_interrupts():
    service = ChatThreadService(object(), _Agent(_snapshot()))
    service.repository = _Repository()

    history = asyncio.run(service.get_chat_history(uuid4(), 1))

    assert history.interrupt is None
