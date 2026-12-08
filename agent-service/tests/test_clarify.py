import asyncio
import inspect
from types import SimpleNamespace

from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph

import app.agents.clarify as clarify
import app.agents.orchestrator as orchestrator
from app.agents.schemas import AgentState, RouteResult


def test_needs_clarification_for_plan_without_scene():
    assert clarify.needs_clarification("帮我出一份运维方案", {})


def test_needs_clarification_skips_when_scene_present():
    assert not clarify.needs_clarification("帮我出一份过温降额处置方案", {})


def test_needs_clarification_skips_after_answers():
    state = {"clarify_answers": {"scene": "电池簇压差", "goal": "处置步骤"}}
    assert not clarify.needs_clarification("再推荐一份方案", state)


def test_needs_clarification_skips_document_questions():
    assert not clarify.needs_clarification("文档里的处置步骤是什么", {})
    assert not clarify.needs_clarification("这个参数阈值是多少", {})


def test_clarify_node_payload_and_answers(monkeypatch):
    captured = {}

    def fake_interrupt(payload):
        captured.update(payload)
        return {"scene": "电池簇压差", "goal": "处置步骤"}

    monkeypatch.setattr(clarify, "interrupt", fake_interrupt)

    result = clarify.clarify_node({})

    assert captured["kind"] == "clarify"
    assert [item["id"] for item in captured["questions"]] == ["scene", "goal"]
    assert result == {
        "clarify_answers": {"scene": "电池簇压差", "goal": "处置步骤"}
    }


def test_agent_state_keeps_clarify_answers():
    builder = StateGraph(AgentState)
    builder.add_node(
        "clarify",
        lambda _: {"clarify_answers": {"scene": "电池簇压差"}},
    )
    builder.add_edge(START, "clarify")
    builder.add_edge("clarify", END)
    graph = builder.compile()

    result = graph.invoke({"messages": []})

    assert result["clarify_answers"] == {"scene": "电池簇压差"}


def _capture_traces(monkeypatch):
    monkeypatch.setattr(
        orchestrator,
        "get_stream_writer",
        lambda: lambda _event: None,
    )


def _route_node(monkeypatch, message: str, state: dict | None = None):
    _capture_traces(monkeypatch)

    async def fake_aroute(_message, _context):
        return RouteResult(
            intent="recommendation_plan",
            reason="推荐方案",
        )

    monkeypatch.setattr(
        orchestrator,
        "get_router",
        lambda: SimpleNamespace(aroute=fake_aroute),
    )
    payload = state or {}
    payload.update(
        {
            "messages": [HumanMessage(message)],
            "active_workflow": "fallback",
            "previous_workflow": "fallback",
        }
    )
    return orchestrator.route_node(payload)


def _goto(command):
    result = command
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    return result


def test_route_node_goes_to_clarify_for_underspecified_plan(monkeypatch):
    command = _goto(_route_node(monkeypatch, "帮我出一份运维方案"))

    assert command.goto == "clarify"
    assert command.update["active_workflow"] == "recommendation_plan"


def test_route_node_skips_clarify_when_scene_present(monkeypatch):
    command = _goto(_route_node(monkeypatch, "帮我出一份过温降额处置方案"))

    assert command.goto == "recommendation_plan"


def test_route_node_skips_clarify_for_document_question(monkeypatch):
    command = _goto(_route_node(monkeypatch, "文档里的处置步骤是什么"))

    assert command.goto == "recommendation_plan"


def test_route_node_skips_clarify_after_answers(monkeypatch):
    command = _goto(
        _route_node(
            monkeypatch,
            "再推荐一份方案",
            {"clarify_answers": {"scene": "电池簇压差"}},
        )
    )

    assert command.goto == "recommendation_plan"


def test_init_orchestrator_registers_clarify(monkeypatch):
    async def fake_advisor(checkpointer=None):
        return lambda _state: {}

    def fake_chitchat():
        return lambda _state: {}

    monkeypatch.setattr(orchestrator, "init_advisor", fake_advisor)
    monkeypatch.setattr(orchestrator, "init_chitchat_agent", fake_chitchat)

    graph = asyncio.run(orchestrator.init_orchestrator(None))

    assert "clarify" in graph.nodes
    assert "recommendation_plan" in graph.nodes
