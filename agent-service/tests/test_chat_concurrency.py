import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage

from app.modules.chat import router as chat_router
from app.modules.chat.exceptions import ChatBusyError, InterruptConsumedError
from app.modules.chat.schemas import ChatRequest
from app.modules.chat.service import (
    ChatService,
    _build_resume,
    _collect_pending_interrupts,
)
from app.modules.chat.thread_lock import ThreadLockRegistry


def test_thread_lock_rejects_second_enter_until_exit():
    registry = ThreadLockRegistry()
    thread_id = uuid4()

    assert registry.try_enter(thread_id) is True
    assert registry.try_enter(thread_id) is False

    registry.exit(thread_id)

    assert registry.try_enter(thread_id) is True


def test_thread_lock_keeps_different_threads_independent():
    registry = ThreadLockRegistry()
    first, second = uuid4(), uuid4()

    assert registry.try_enter(first) is True
    assert registry.try_enter(second) is True

    registry.exit(first)

    assert registry.try_enter(first) is True
    assert registry.try_enter(second) is False


def test_chat_busy_error_uses_conflict_envelope_code():
    assert ChatBusyError.status_code == 409
    assert ChatBusyError.code == "CHAT_BUSY"


def test_interrupt_consumed_error_uses_conflict_envelope_code():
    assert InterruptConsumedError.status_code == 409
    assert InterruptConsumedError.code == "INTERRUPT_CONSUMED"


class _Session:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


class _Repository:
    def __init__(self):
        self.find_owned_calls = 0

    async def find_owned(self, thread_id, user_id):
        self.find_owned_calls += 1
        return object()


class _Agent:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.state_calls = 0
        self.updates = []

    async def aget_state(self, config):
        self.state_calls += 1
        return self.snapshot

    async def aupdate_state(self, config, update):
        self.updates.append(update)


class _StopAgent(_Agent):
    async def astream_events(self, *args, **kwargs):
        raise RuntimeError("stop before graph execution")


def _snapshot(*, interrupts=None, tasks=None, messages=None):
    return SimpleNamespace(
        values={"messages": messages or []},
        interrupts=interrupts or [],
        tasks=tasks or [],
    )


def _interrupt(interrupt_id: str, kind: str):
    return SimpleNamespace(id=interrupt_id, value={"kind": kind})


def _build_service(snapshot, *, agent_cls=_StopAgent):
    session = _Session()
    agent = agent_cls(snapshot)
    service = ChatService(session, agent)
    repository = _Repository()
    service.repository = repository
    return service, session, agent, repository


def test_collect_pending_interrupts_deduplicates_by_id():
    snapshot = _snapshot(
        interrupts=[_interrupt("i-1", "clarify")],
        tasks=[
            SimpleNamespace(interrupts=[_interrupt("i-1", "clarify")]),
            SimpleNamespace(interrupts=[_interrupt("i-2", "plan")]),
        ],
    )

    assert _collect_pending_interrupts(snapshot) == {
        "i-1": {"kind": "clarify"},
        "i-2": {"kind": "plan"},
    }


def test_preflight_commits_and_stream_chat_does_not_recheck_ownership():
    service, session, _agent, repository = _build_service(_snapshot())
    request = ChatRequest(thread_id=uuid4(), message="你好")

    preflight = asyncio.run(service.preflight(1, request))

    assert session.commits == 1
    assert repository.find_owned_calls == 1

    async def consume_first_event():
        generator = service.stream_chat(1, request, preflight)
        try:
            return await anext(generator)
        finally:
            await generator.aclose()

    event = asyncio.run(consume_first_event())

    assert event.event == "error"
    assert repository.find_owned_calls == 1


def test_preflight_rejects_interrupt_that_is_no_longer_pending():
    service, session, _agent, _repository = _build_service(_snapshot())
    request = ChatRequest(
        thread_id=uuid4(),
        decision={"i-1": {"action": "approve"}},
    )

    with pytest.raises(InterruptConsumedError):
        asyncio.run(service.preflight(1, request))

    assert session.commits == 0


def test_preflight_builds_resume_only_for_pending_interrupts():
    snapshot = _snapshot(
        interrupts=[_interrupt("i-1", "plan"), _interrupt("i-2", "clarify")],
    )
    service, _session, _agent, _repository = _build_service(snapshot)
    request = ChatRequest(
        thread_id=uuid4(),
        decision={"i-1": {"action": "approve"}},
    )

    preflight = asyncio.run(service.preflight(1, request))

    assert preflight.has_pending_interrupt is True
    assert preflight.resume == {
        "i-1": {"action": "approve", "_interrupt_id": "i-1"},
    }


def test_build_resume_injects_id_only_for_plan_interrupts():
    pending = {
        "i-plan": {"kind": "plan"},
        "i-clarify": {"kind": "clarify"},
    }
    decision = {
        "i-plan": {"action": "approve"},
        "i-clarify": {"scene": "设备过温/降额"},
    }

    assert _build_resume(decision, pending) == {
        "i-plan": {"action": "approve", "_interrupt_id": "i-plan"},
        "i-clarify": {"scene": "设备过温/降额"},
    }


def test_drop_orphan_tool_calls_skips_when_interrupt_is_pending():
    message = AIMessage(
        content="",
        id="m-1",
        tool_calls=[
            {"id": "call-1", "name": "save_ops_plan", "args": {}},
        ],
    )
    snapshot = _snapshot(
        interrupts=[_interrupt("i-1", "plan")],
        messages=[message],
    )
    service, _session, agent, _repository = _build_service(snapshot)
    config = {"configurable": {"thread_id": str(uuid4())}}

    asyncio.run(
        service._drop_orphan_tool_calls(config, snapshot, has_pending_interrupt=True)
    )

    assert agent.updates == []


def test_drop_orphan_tool_calls_removes_orphans_without_pending_interrupt():
    message = AIMessage(
        content="",
        id="m-1",
        tool_calls=[
            {"id": "call-1", "name": "save_ops_plan", "args": {}},
        ],
    )
    snapshot = _snapshot(messages=[message])
    service, _session, agent, _repository = _build_service(snapshot)
    config = {"configurable": {"thread_id": str(uuid4())}}

    asyncio.run(
        service._drop_orphan_tool_calls(config, snapshot, has_pending_interrupt=False)
    )

    assert len(agent.updates) == 1


class _FakeChatService:
    def __init__(self):
        self.preflight_threads = []

    async def preflight(self, user_id, request):
        self.preflight_threads.append(request.thread_id)
        return SimpleNamespace()


def test_chat_context_holds_lock_until_generator_closes():
    thread_id = uuid4()
    payload = ChatRequest(thread_id=thread_id, message="你好")
    user = SimpleNamespace(id=1)
    service = _FakeChatService()

    async def scenario():
        first = chat_router.get_chat_context(payload, user, service)
        context = await anext(first)
        assert context[0] is payload

        with pytest.raises(ChatBusyError):
            await anext(chat_router.get_chat_context(payload, user, service))

        await first.aclose()

        retry = chat_router.get_chat_context(payload, user, service)
        context = await anext(retry)
        assert context[0] is payload
        await retry.aclose()

    asyncio.run(scenario())
