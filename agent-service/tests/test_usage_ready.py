import asyncio
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from starlette.exceptions import HTTPException as StarletteHTTPException

import app.infra.database as database_module
import app.main as main_module
from app.core.exceptions import (
    ApplicationError,
    application_error_handler,
    http_exception_handler,
    validation_error_handler,
)
from app.core.ratelimit import (
    InMemoryRateLimiter,
    PLAN_LIMITS,
    plan_for_role,
    reset_rate_limiter,
)
from app.core.request_context import RequestContextMiddleware
from app.modules.chat import service
from app.modules.chat.schemas import ChatRequest


class _FakeRepository:
    async def find_owned(self, thread_id, user_id):
        return object()


class _FakeStream:
    def __init__(self, events):
        self.events = events

    def __aiter__(self):
        async def generate():
            for event in self.events:
                yield event

        return generate()

    async def interrupts(self):
        return []


class _StreamingAgent:
    def __init__(self, events):
        self.events = events

    async def astream_events(self, *args, **kwargs):
        return _FakeStream(self.events)

    async def aget_state(self, config):
        return None

    async def aupdate_state(self, config, update):
        return None


class _FailingAgent:
    def __init__(self, exc):
        self.exc = exc

    async def astream_events(self, *args, **kwargs):
        raise self.exc

    async def aget_state(self, config):
        return None

    async def aupdate_state(self, config, update):
        return None


def _collect(agent):
    service_obj = service.ChatService(object(), agent)
    service_obj.repository = _FakeRepository()
    request = ChatRequest(thread_id=uuid4(), message="你好")
    preflight = service.ChatPreflight(
        config={"configurable": {"thread_id": str(request.thread_id)}},
        resume=None,
        snapshot=None,
        pending_interrupts={},
    )

    async def run():
        return [
            event
            async for event in service_obj.stream_chat(1, request, preflight)
        ]

    return asyncio.run(run())


def _message_event(text: str, usage: dict | None = None):
    message = AIMessage(content=text, usage_metadata=usage)
    return {"method": "messages", "params": {"data": [message]}}


def _delta_event(text: str):
    return {"method": "messages", "params": {"data": [{"delta": {"text": text}}]}}


def _usage_event(events):
    return next(event for event in events if event.event == "usage")


def test_usage_event_uses_real_metadata():
    events = _collect(
        _StreamingAgent(
            [
                _message_event(
                    "回答",
                    {
                        "input_tokens": 10,
                        "output_tokens": 5,
                        "total_tokens": 15,
                    },
                )
            ]
        )
    )

    usage = _usage_event(events)
    assert usage.data == {
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "total_tokens": 15,
        "estimated": False,
    }
    names = [event.event for event in events]
    assert names.index("usage") < names.index("done")


def test_usage_event_estimates_when_missing():
    events = _collect(_StreamingAgent([_message_event("回答")]))

    usage = _usage_event(events)
    assert usage.data == {
        "prompt_tokens": len("你好"),
        "completion_tokens": len("回答"),
        "total_tokens": len("你好") + len("回答"),
        "estimated": True,
    }


def test_usage_event_estimates_from_deltas():
    events = _collect(_StreamingAgent([_delta_event("回答")]))

    usage = _usage_event(events)
    assert usage.data["completion_tokens"] == len("回答")
    assert usage.data["estimated"] is True


def test_error_stream_has_no_usage_or_done():
    events = _collect(_FailingAgent(TimeoutError("slow")))

    assert [event.event for event in events] == ["error"]
    assert events[0].data["code"] == "LLM_TIMEOUT"


def test_plan_for_role():
    assert plan_for_role("pro") == "pro"
    assert plan_for_role("admin") == "pro"
    assert plan_for_role("user") == "free"
    assert plan_for_role(None) == "free"


def test_rate_limiter_blocks_and_recovers_after_window():
    limiter = InMemoryRateLimiter(window_seconds=0.05)

    assert limiter.allow("key", 2) == (True, 0)
    assert limiter.allow("key", 2) == (True, 0)
    allowed, retry_after = limiter.allow("key", 2)
    assert allowed is False
    assert retry_after >= 1

    time.sleep(0.06)
    assert limiter.allow("key", 2) == (True, 0)


def test_rate_limiter_limits_match_plan_limits():
    limiter = InMemoryRateLimiter(window_seconds=60)

    for _ in range(PLAN_LIMITS["free"]):
        assert limiter.allow("free-user", PLAN_LIMITS["free"])[0] is True
    assert limiter.allow("free-user", PLAN_LIMITS["free"])[0] is False

    for _ in range(PLAN_LIMITS["pro"]):
        assert limiter.allow("pro-user", PLAN_LIMITS["pro"])[0] is True
    assert limiter.allow("pro-user", PLAN_LIMITS["pro"])[0] is False


def test_free_user_gets_429_with_retry_after(monkeypatch):
    reset_rate_limiter()
    user = SimpleNamespace(id=123, role="user")
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(ApplicationError, application_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.dependency_overrides[main_module.get_current_user] = lambda: user

    @app.get("/chat", dependencies=[Depends(main_module.enforce_chat_rate_limit)])
    def chat():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(PLAN_LIMITS["free"]):
        assert client.get("/chat").status_code == 200

    response = client.get("/chat")
    assert response.status_code == 429
    assert response.headers["Retry-After"]
    assert response.json()["code"] == "RATE_LIMITED"
    reset_rate_limiter()


def test_pro_user_can_make_more_requests():
    reset_rate_limiter()
    user = SimpleNamespace(id=456, role="pro")

    async def run():
        for _ in range(PLAN_LIMITS["pro"]):
            await main_module.enforce_chat_rate_limit(user=user)
        with pytest.raises(HTTPException) as exc_info:
            await main_module.enforce_chat_rate_limit(user=user)
        return exc_info.value

    exc = asyncio.run(run())
    assert exc.status_code == 429
    assert exc.headers["Retry-After"]
    reset_rate_limiter()


def _ready_client(monkeypatch, *, postgres_ok=True, milvus_ok=True):
    async def fake_check_database():
        if not postgres_ok:
            raise RuntimeError("postgres down")

    def fake_check_milvus():
        if isinstance(milvus_ok, Exception):
            raise milvus_ok
        return milvus_ok

    monkeypatch.setattr(database_module, "check_database", fake_check_database)
    monkeypatch.setattr(main_module, "_check_milvus", fake_check_milvus)
    return TestClient(main_module.app)


def test_ready_returns_200_when_dependencies_are_up(monkeypatch):
    client = _ready_client(monkeypatch)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "postgres": True,
        "milvus": True,
    }


def test_ready_returns_503_when_milvus_is_down(monkeypatch):
    client = _ready_client(monkeypatch, milvus_ok=False)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["milvus"] is False
    assert client.get("/health").status_code == 200


def test_ready_returns_503_when_postgres_is_down(monkeypatch):
    client = _ready_client(monkeypatch, postgres_ok=False)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["postgres"] is False
    assert client.get("/health").status_code == 200


def test_ready_returns_503_when_milvus_raises(monkeypatch):
    client = _ready_client(monkeypatch, milvus_ok=RuntimeError("milvus down"))

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["milvus"] is False
