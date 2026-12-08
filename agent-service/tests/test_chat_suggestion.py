import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.agents import suggestion as suggestion_module
from app.agents.suggestion import (
    MAX_MESSAGE_CHARS,
    MAX_SUGGESTION_CHARS,
    build_context,
    clean_suggestion,
    generate_suggestion,
)
from app.core.config import settings
from app.modules.chat import service as chat_service_module
from app.modules.chat.exceptions import SuggestionThreadNotFoundError
from app.modules.chat.service import ChatService


def test_build_context_keeps_text_messages_and_truncates():
    long_question = "问" * 400
    messages = [
        HumanMessage(content=long_question),
        AIMessage(content=""),
        AIMessage(
            content="我先查一下文档。",
            tool_calls=[
                {
                    "id": "call-1",
                    "name": "retrieve_document_chunks",
                    "args": {"query": "过温"},
                }
            ],
        ),
        ToolMessage(content="工具输出不应进入上下文", tool_call_id="call-1"),
        AIMessage(content="建议先检查散热风道。"),
    ]

    context = build_context(messages)

    assert context is not None
    lines = context.splitlines()
    assert lines[0].startswith("用户：")
    assert len(lines[0]) == len("用户：") + MAX_MESSAGE_CHARS
    assert "工具输出不应进入上下文" not in context
    assert "我先查一下文档" not in context
    assert "建议先检查散热风道" in context


def test_build_context_requires_a_full_exchange():
    assert build_context([]) is None
    assert build_context([HumanMessage(content="你好")]) is None
    assert build_context([AIMessage(content="您好")]) is None


def test_build_context_limits_to_recent_six_messages():
    messages = []
    for index in range(10):
        messages.append(HumanMessage(content=f"问{index}"))
        messages.append(AIMessage(content=f"答{index}"))

    context = build_context(messages)

    assert context is not None
    lines = context.splitlines()
    assert len(lines) == 6
    assert "问7" in context
    assert "问6" not in context


def test_clean_suggestion_strips_quotes_markdown_and_newlines():
    assert clean_suggestion('  “**PCS 过温后先查什么？**”\n') == "PCS 过温后先查什么？"


def test_clean_suggestion_rejects_empty_or_non_string():
    assert clean_suggestion("   ") is None
    assert clean_suggestion(None) is None
    assert clean_suggestion(123) is None


def test_clean_suggestion_truncates_to_limit():
    result = clean_suggestion("问" * 80)

    assert result is not None
    assert len(result) == MAX_SUGGESTION_CHARS


class _FakeSuggester:
    def __init__(self, *, result=None, error=None, delay=0.0):
        self.result = result
        self.error = error
        self.delay = delay

    async def agenerate(self, context: str):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.result


def _exchange():
    return [HumanMessage(content="PCS 报过温降额"), AIMessage(content="请先检查散热风道")]


def test_generate_suggestion_returns_none_when_model_fails(monkeypatch):
    monkeypatch.setattr(
        suggestion_module,
        "get_suggester",
        lambda: _FakeSuggester(error=RuntimeError("boom")),
    )

    assert asyncio.run(generate_suggestion(_exchange())) is None


def test_generate_suggestion_returns_none_on_timeout(monkeypatch):
    monkeypatch.setattr(suggestion_module, "GENERATION_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(
        suggestion_module,
        "get_suggester",
        lambda: _FakeSuggester(result="应该先查什么？", delay=0.05),
    )

    assert asyncio.run(generate_suggestion(_exchange())) is None


def test_generate_suggestion_returns_cleaned_text(monkeypatch):
    monkeypatch.setattr(
        suggestion_module,
        "get_suggester",
        lambda: _FakeSuggester(result='"下一步应该检查哪些项目？"'),
    )

    assert (
        asyncio.run(generate_suggestion(_exchange()))
        == "下一步应该检查哪些项目？"
    )


class _Session:
    def __init__(self):
        self.commits = 0
        self.added = []

    async def commit(self):
        self.commits += 1

    def add(self, obj):
        self.added.append(obj)


class _Repository:
    def __init__(self, *, owned=True):
        self.owned = owned
        self.calls = 0

    async def find_owned(self, thread_id, user_id):
        self.calls += 1
        return object() if self.owned else None


class _Agent:
    def __init__(self, messages):
        self.messages = messages
        self.state_calls = 0
        self.updates = []

    async def aget_state(self, config):
        self.state_calls += 1
        return SimpleNamespace(values={"messages": self.messages})

    async def aupdate_state(self, config, update):
        self.updates.append(update)


def _build_service(*, owned=True, messages=None):
    service = ChatService(_Session(), _Agent(messages or []))
    repository = _Repository(owned=owned)
    service.repository = repository
    return service, repository


def test_suggest_returns_generated_text_without_writes(monkeypatch):
    service, repository = _build_service(messages=_exchange())
    received = []

    async def fake_generate(messages):
        received.append(messages)
        return "下一步应该检查哪些项目？"

    monkeypatch.setattr(chat_service_module, "generate_suggestion", fake_generate)

    result = asyncio.run(service.suggest(1, uuid4()))

    assert result == "下一步应该检查哪些项目？"
    assert received and received[0] == service.agent.messages
    assert repository.calls == 1
    assert service.session.commits == 1
    assert service.session.added == []
    assert service.agent.updates == []


def test_suggest_returns_none_without_a_full_exchange(monkeypatch):
    service, _ = _build_service(messages=[])
    monkeypatch.setattr(
        suggestion_module,
        "get_suggester",
        lambda: pytest.fail("上下文不足时不应调用模型"),
    )

    assert asyncio.run(service.suggest(1, uuid4())) is None
    assert service.agent.state_calls == 1


def test_suggest_returns_none_when_generation_fails(monkeypatch):
    service, _ = _build_service(messages=_exchange())
    monkeypatch.setattr(
        suggestion_module,
        "get_suggester",
        lambda: _FakeSuggester(error=RuntimeError("boom")),
    )

    assert asyncio.run(service.suggest(1, uuid4())) is None
    assert service.agent.updates == []


def test_suggest_rejects_foreign_thread():
    service, _ = _build_service(owned=False)

    with pytest.raises(SuggestionThreadNotFoundError) as exc_info:
        asyncio.run(service.suggest(1, uuid4()))

    assert exc_info.value.status_code == 404
    assert service.session.commits == 0
    assert service.agent.state_calls == 0


def test_suggest_skips_work_when_disabled(monkeypatch):
    monkeypatch.setattr(settings.llm, "suggestion_enabled", False)
    service, repository = _build_service(messages=_exchange())
    monkeypatch.setattr(
        suggestion_module,
        "get_suggester",
        lambda: pytest.fail("关闭建议时不应调用模型"),
    )

    assert asyncio.run(service.suggest(1, uuid4())) is None
    assert repository.calls == 0
    assert service.session.commits == 0
    assert service.agent.state_calls == 0
