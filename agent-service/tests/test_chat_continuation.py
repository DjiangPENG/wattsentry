import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import ValidationError

from app.core.config import settings
from app.modules.chat import service as chat_service_module
from app.modules.chat.schemas import ChatRequest
from app.modules.chat.service import CONTINUATION_PROMPT, ChatPreflight, ChatService
from app.modules.chat_thread.service import ChatThreadService


class _Session:
    async def commit(self):
        pass


class _Repository:
    async def find_owned(self, thread_id, user_id):
        return object()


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


class _CaptureAgent:
    def __init__(self):
        self.inputs = []

    async def astream_events(self, _input, config, **kwargs):
        self.inputs.append(_input)
        raise RuntimeError("stop before graph execution")

    async def aupdate_state(self, config, update):
        pass


def _capture_input(request: ChatRequest) -> dict:
    agent = _CaptureAgent()

    async def scenario():
        service = ChatService(_Session(), agent)
        generator = service.stream_chat(1, request, _preflight())
        try:
            await anext(generator)
        finally:
            await generator.aclose()

    asyncio.run(scenario())
    return agent.inputs[0]


def test_continuation_request_does_not_require_message():
    request = ChatRequest(thread_id=uuid4(), continuation=True)

    assert request.continuation is True
    assert request.message is None


def test_continuation_rejects_other_inputs():
    with pytest.raises(ValidationError):
        ChatRequest(thread_id=uuid4(), message="继续", continuation=True)

    with pytest.raises(ValidationError):
        ChatRequest(thread_id=uuid4())


def test_continuation_uses_hidden_prompt_as_agent_input():
    _input = _capture_input(ChatRequest(thread_id=uuid4(), continuation=True))

    message = _input["messages"][0]
    assert isinstance(message, HumanMessage)
    assert message.content == CONTINUATION_PROMPT
    assert message.additional_kwargs.get("continuation") is True


def test_normal_message_input_is_unchanged():
    _input = _capture_input(ChatRequest(thread_id=uuid4(), message="你好"))

    message = _input["messages"][0]
    assert isinstance(message, HumanMessage)
    assert message.content == "你好"
    assert not message.additional_kwargs.get("continuation")


class _HistoryAgent:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    async def aget_state(self, config):
        return self.snapshot


def _history(*, messages, additional_info=None, trace_info=None):
    service = ChatThreadService(
        object(),
        _HistoryAgent(
            SimpleNamespace(
                values={
                    "messages": messages,
                    "additional_info": additional_info or {},
                    "trace_info": trace_info or {},
                },
                interrupts=[],
                tasks=[],
            )
        ),
    )
    service.repository = _Repository()
    return asyncio.run(service.get_chat_history(uuid4(), 1))


def test_history_merges_continuation_into_previous_answer():
    hidden = HumanMessage(
        content=CONTINUATION_PROMPT,
        id="u2",
        additional_kwargs={"continuation": True},
    )
    trace = {"id": "t-1", "kind": "tool", "title": "检索知识库", "status": "done"}
    history = _history(
        messages=[
            HumanMessage(content="PCS 过温怎么处理？", id="u1"),
            AIMessage(content="请先检查散热风道。", id="a1"),
            hidden,
            AIMessage(content="再检查滤网。", id="a2"),
        ],
        additional_info={
            "a1": {"ref-a": {"number": 1, "refId": "ref-a", "doc_name": "手册"}},
            "a2": {"ref-b": {"number": 1, "refId": "ref-b", "doc_name": "手册"}},
        },
        trace_info={"a1": [trace], "a2": [trace]},
    )

    assert [message.role for message in history.messages] == ["user", "assistant"]
    answer = history.messages[1]
    assert answer.content == "请先检查散热风道。再检查滤网。"
    assert answer.additional_info is not None
    assert answer.additional_info["ref-a"]["number"] == 1
    assert answer.additional_info["ref-b"]["number"] == 2
    assert answer.trace is not None and len(answer.trace) == 2


def test_history_keeps_unrelated_consecutive_answers_separate():
    history = _history(
        messages=[
            HumanMessage(content="问题", id="u1"),
            AIMessage(content="回答一", id="a1"),
            AIMessage(content="回答二", id="a2"),
        ],
    )

    assert [message.content for message in history.messages] == [
        "问题",
        "回答一",
        "回答二",
    ]


class _SuggestionAgent:
    def __init__(self, messages):
        self.messages = messages

    async def aget_state(self, config):
        return SimpleNamespace(values={"messages": self.messages})


def test_suggestion_ignores_hidden_continuation(monkeypatch):
    monkeypatch.setattr(settings.llm, "suggestion_enabled", True)
    messages = [
        HumanMessage(content="问题", id="u1"),
        AIMessage(content="回答", id="a1"),
        HumanMessage(
            content=CONTINUATION_PROMPT,
            id="u2",
            additional_kwargs={"continuation": True},
        ),
        AIMessage(content="续写", id="a2"),
    ]
    service = ChatService(_Session(), _SuggestionAgent(messages))
    service.repository = _Repository()
    received = []

    async def fake_generate(items):
        received.append(items)
        return "下一步检查什么？"

    monkeypatch.setattr(chat_service_module, "generate_suggestion", fake_generate)

    assert asyncio.run(service.suggest(1, uuid4())) == "下一步检查什么？"
    assert len(received[0]) == 3
    assert all(
        not (
            isinstance(message, HumanMessage)
            and message.additional_kwargs.get("continuation")
        )
        for message in received[0]
    )
