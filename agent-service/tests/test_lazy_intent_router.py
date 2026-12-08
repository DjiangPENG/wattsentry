import asyncio

import pytest
from langchain_core.messages import HumanMessage
from langgraph.graph import END

import app.agents.intent_router as intent_router_module
import app.agents.orchestrator as orchestrator
from app.agents.schemas import RouteResult


class _FakeRouter:
    def __init__(self, result) -> None:
        self.result = result
        self.calls = []

    async def aroute(self, message: str, context: str):
        self.calls.append((message, context))
        return self.result


@pytest.fixture
def fake_router(monkeypatch):
    created = []

    def factory():
        router = _FakeRouter(RouteResult(intent="fallback", reason="测试兜底"))
        created.append(router)
        return router

    monkeypatch.setattr(intent_router_module, "IntentRouter", factory)
    monkeypatch.setattr(intent_router_module, "_router", None)
    return created


def test_get_router_is_lazy_and_singleton(fake_router):
    assert fake_router == []

    first = intent_router_module.get_router()
    assert fake_router == [first]

    assert intent_router_module.get_router() is first
    assert len(fake_router) == 1


def test_route_node_uses_get_router(monkeypatch):
    router = _FakeRouter(RouteResult(intent="ticket", reason="进入ticket流程"))
    monkeypatch.setattr(orchestrator, "get_router", lambda: router)
    monkeypatch.setattr(
        orchestrator,
        "get_stream_writer",
        lambda: (lambda payload: None),
    )

    command = asyncio.run(
        orchestrator.route_node(
            {
                "messages": [HumanMessage("帮我查工单")],
                "active_workflow": "",
            }
        )
    )

    assert router.calls == [("帮我查工单", "上轮对话工作流:\n上轮对话AI回复:")]
    assert command.goto == "ticket"
    assert command.update["active_workflow"] == "ticket"


def test_route_node_keeps_social_reply_path(monkeypatch):
    router = _FakeRouter("您好，我是您的网优助手。")
    monkeypatch.setattr(orchestrator, "get_router", lambda: router)
    monkeypatch.setattr(
        orchestrator,
        "get_stream_writer",
        lambda: (lambda payload: None),
    )

    command = asyncio.run(
        orchestrator.route_node(
            {
                "messages": [HumanMessage("你好")],
                "active_workflow": "",
            }
        )
    )

    assert command.goto == END
    assert command.update["active_workflow"] == "chitchat"
    assert command.update["messages"][0].content == "您好，我是您的网优助手。"
