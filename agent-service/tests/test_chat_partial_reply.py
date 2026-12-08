import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage

from app.modules.chat.schemas import ChatRequest
from app.modules.chat.service import ChatPreflight, ChatService


class _Session:
    async def commit(self):
        pass


class _Agent:
    def __init__(self, stream, *, fail_update: bool = False):
        self._stream = stream
        self.fail_update = fail_update
        self.updates: list[dict] = []

    async def astream_events(self, *args, **kwargs):
        return self._stream

    async def aupdate_state(self, config, update):
        self.updates.append(update)
        if self.fail_update:
            raise RuntimeError("write failed")


async def _stream_then_cancel(parts: list[str]):
    for text in parts:
        yield {
            "method": "messages",
            "params": {"data": [{"delta": {"text": text}}]},
        }
    raise asyncio.CancelledError


async def _stream_tool_message_then_cancel():
    yield {
        "method": "messages",
        "params": {
            "data": [
                AIMessage(
                    content="",
                    id="m-tool",
                    tool_calls=[
                        {
                            "id": "call-1",
                            "name": "retrieve_document_chunks",
                            "args": {},
                        }
                    ],
                )
            ]
        },
    }
    yield {
        "method": "messages",
        "params": {"data": [{"delta": {"text": "半截"}}]},
    }
    raise asyncio.CancelledError


async def _stream_with_metadata_then_cancel():
    yield {
        "method": "messages",
        "params": {"data": [{"delta": {"text": "部分"}}]},
    }
    yield {
        "method": "custom",
        "params": {
            "data": {
                "type": "trace",
                "data": {
                    "id": "t-1",
                    "kind": "tool",
                    "title": "检索知识库",
                    "status": "done",
                },
            }
        },
    }
    yield {
        "method": "custom",
        "params": {
            "data": {
                "type": "additional_info",
                "data": {
                    "ref-a": {
                        "doc_id": 1,
                        "doc_name": "手册",
                        "section_path": [],
                        "content": "原文",
                    }
                },
            }
        },
    }
    raise asyncio.CancelledError


async def _stream_cancel_immediately():
    raise asyncio.CancelledError
    yield  # pragma: no cover


def _preflight() -> ChatPreflight:
    return ChatPreflight(
        config={"configurable": {"thread_id": str(uuid4())}},
        resume=None,
        snapshot=SimpleNamespace(
            values={"messages": []},
            interrupts=[],
            tasks=[],
        ),
        pending_interrupts={},
    )


def _run_stream(agent: _Agent) -> list:
    async def scenario():
        service = ChatService(_Session(), agent)
        request = ChatRequest(thread_id=uuid4(), message="问题")
        events = []
        with pytest.raises(asyncio.CancelledError):
            async for event in service.stream_chat(1, request, _preflight()):
                events.append(event)
        return events

    return asyncio.run(scenario())


def test_cancelled_stream_persists_partial_reply():
    agent = _Agent(_stream_then_cancel(["部分", "回答"]))

    events = _run_stream(agent)

    assert [event.data for event in events] == ["部分", "回答"]
    assert len(agent.updates) == 1
    message = agent.updates[0]["messages"][0]
    assert isinstance(message, AIMessage)
    assert message.content == "部分回答"


def test_cancelled_stream_persists_sources_and_trace():
    agent = _Agent(_stream_with_metadata_then_cancel())

    events = _run_stream(agent)

    message_events = [event.data for event in events if event.event == "message"]
    assert message_events == ["部分"]
    assert len(agent.updates) == 1
    update = agent.updates[0]
    message = update["messages"][0]
    assert isinstance(message, AIMessage)
    assert message.content == "部分"
    message_id = message.id
    assert update["additional_info"][message_id]["ref-a"]["refId"] == "ref-a"
    assert update["additional_info"][message_id]["ref-a"]["number"] == 1
    assert update["trace_info"][message_id][0]["id"] == "t-1"


def test_tool_call_message_does_not_block_partial_persistence():
    agent = _Agent(_stream_tool_message_then_cancel())

    _run_stream(agent)

    assert len(agent.updates) == 1
    message = agent.updates[0]["messages"][0]
    assert isinstance(message, AIMessage)
    assert message.content == "半截"


def test_cancelled_stream_without_output_writes_nothing():
    agent = _Agent(_stream_cancel_immediately())

    _run_stream(agent)

    assert agent.updates == []


def test_persist_failure_does_not_swallow_cancellation():
    agent = _Agent(_stream_then_cancel(["半截"]), fail_update=True)

    events = _run_stream(agent)

    assert [event.data for event in events] == ["半截"]
    assert len(agent.updates) == 1
