import asyncio
import os
from uuid import uuid4

import httpx
from openai import APITimeoutError

import app.agents.deep_ops as deep_ops
from app.core.config import settings
from app.core.exceptions import ApplicationError
from app.modules.chat import service
from app.modules.chat.schemas import ChatRequest


class _FakeRepository:
    async def find_owned(self, thread_id, user_id):
        return object()


class _FailingAgent:
    def __init__(self, exc):
        self.exc = exc

    async def astream_events(self, *args, **kwargs):
        raise self.exc

    async def aget_state(self, config):
        return None

    async def aupdate_state(self, config, update):
        return None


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


class _ConflictError(ApplicationError):
    status_code = 409
    code = "SAMPLE_CONFLICT"
    message = "示例冲突"


def _chat_request() -> ChatRequest:
    return ChatRequest(thread_id=uuid4(), message="你好")


def _collect(agent) -> list:
    service_obj = service.ChatService(object(), agent)
    service_obj.repository = _FakeRepository()
    request = _chat_request()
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


def _tool_events(tool_name: str, output: str):
    return [
        {
            "method": "tools",
            "params": {
                "data": {
                    "event": "tool-started",
                    "tool_call_id": "call-1",
                    "tool_name": tool_name,
                    "input": {},
                }
            },
        },
        {
            "method": "tools",
            "params": {
                "data": {
                    "event": "tool-finished",
                    "tool_call_id": "call-1",
                    "output": output,
                }
            },
        },
    ]


def test_timeout_maps_to_llm_timeout():
    events = _collect(_FailingAgent(TimeoutError("slow")))

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].data["code"] == "LLM_TIMEOUT"


def test_api_timeout_maps_to_llm_timeout():
    exc = httpx.Request("POST", "http://example.com")
    events = _collect(_FailingAgent(APITimeoutError(request=exc)))

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].data["code"] == "LLM_TIMEOUT"


def test_retrieval_tool_error_ends_stream_with_stream_error():
    events = _collect(
        _StreamingAgent(
            _tool_events(
                "retrieve_document_chunks",
                "文档检索服务暂时不可用，请告知用户稍后重试。",
            )
        )
    )

    assert events[-1].event == "error"
    assert events[-1].data["code"] == "STREAM_ERROR"
    assert all(event.event != "done" for event in events)


def test_non_retrieval_tool_error_does_not_end_stream():
    events = _collect(
        _StreamingAgent(
            _tool_events(
                "query_candidate_documents",
                "工具执行失败，请告知用户稍后重试。",
            )
        )
    )

    assert "error" not in [event.event for event in events]
    assert events[-1].event == "done"


def test_application_error_keeps_its_code():
    events = _collect(_FailingAgent(_ConflictError()))

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].data["code"] == "SAMPLE_CONFLICT"


def test_init_advisor_passes_timeout_retries_and_base_url(monkeypatch):
    captured = {}
    real_init_chat_model = deep_ops.init_chat_model

    def fake_init_chat_model(**kwargs):
        captured.update(kwargs)
        return real_init_chat_model(**kwargs)

    def fake_create_deep_agent(**kwargs):
        return object()

    monkeypatch.setattr(deep_ops, "init_chat_model", fake_init_chat_model)
    monkeypatch.setattr(deep_ops, "create_deep_agent", fake_create_deep_agent)

    asyncio.run(deep_ops.init_advisor())

    assert captured["base_url"] == settings.llm.base_url
    assert captured["timeout"] == 300
    assert captured["max_retries"] == 2


def test_settings_base_url_has_default():
    if "BASE_URL" not in os.environ:
        assert settings.llm.base_url == "https://api.deepseek.com"
    assert settings.llm.base_url
