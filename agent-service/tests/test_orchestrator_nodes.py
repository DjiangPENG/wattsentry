import asyncio
import inspect
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END

import app.agents.orchestrator as orchestrator
from app.agents.schemas import RouteResult


def _capture_traces(monkeypatch):
    events = []
    monkeypatch.setattr(
        orchestrator,
        "get_stream_writer",
        lambda: events.append,
    )
    return events


def _run_node(node, state):
    result = node(state)
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    return result


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("chitchat", "闲聊"),
        ("recommendation_plan", "推荐方案"),
        ("ticket", "运维工单"),
        ("human_handoff", "转人工"),
        ("fallback", "兜底"),
        (
            "进入ticket流程，recommendation_plan与fallback",
            "进入运维工单流程，推荐方案与兜底",
        ),
    ],
)
def test_sanitize_reason_replaces_internal_workflow_names(reason, expected):
    assert orchestrator._sanitize_reason(reason) == expected


def test_emit_intent_trace_payload(monkeypatch):
    events = _capture_traces(monkeypatch)

    orchestrator._emit_intent_trace("ticket", "进入ticket流程", 12)

    assert events == [
        {
            "type": "trace",
            "data": {
                "id": "intent",
                "kind": "intent",
                "title": "意图识别 · 运维工单",
                "status": "done",
                "reason": "进入运维工单流程",
                "durationMs": 12,
            },
        }
    ]


def test_find_previous_ai_message_returns_latest_ai_before_last_message():
    messages = [
        AIMessage("旧回答"),
        AIMessage("新回答"),
        HumanMessage("本轮问题"),
    ]

    assert orchestrator.find_previous_ai_message(messages) == "新回答"


def test_find_previous_ai_message_skips_tool_call_messages():
    messages = [
        AIMessage("普通回答"),
        AIMessage(
            "带工具的回答",
            tool_calls=[{"name": "retrieve", "args": {}, "id": "call-1"}],
        ),
        HumanMessage("本轮问题"),
    ]

    assert orchestrator.find_previous_ai_message(messages) == "普通回答"


def test_find_previous_ai_message_skips_empty_text():
    messages = [AIMessage(""), HumanMessage("本轮问题")]

    assert orchestrator.find_previous_ai_message(messages) == ""


def test_find_previous_ai_message_excludes_last_message():
    messages = [AIMessage("之前的回答"), AIMessage("最后一条消息")]

    assert orchestrator.find_previous_ai_message(messages) == "之前的回答"


def test_find_previous_ai_message_returns_empty_without_ai():
    assert orchestrator.find_previous_ai_message([HumanMessage("问题")]) == ""


@pytest.mark.parametrize(
    ("node", "expected"),
    [
        (orchestrator.chitchat_node, "你好，今天想聊点什么？"),
        (orchestrator.recommendation_node, "运维推荐工作流暂未接入。"),
        (orchestrator.ticket_node, "运维工单工作流暂未接入。"),
        (orchestrator.human_handoff_node, "已记录转人工请求，后续可接入人工客服系统。"),
        (
            orchestrator.fallback_node,
            "我还不能确定你的需求，请说明是想咨询运维、推荐方案还是办理运维工单。",
        ),
    ],
)
def test_workflow_nodes_return_fixed_reply(node, expected):
    result = _run_node(node, {})

    assert len(result["messages"]) == 1
    message = result["messages"][0]
    assert isinstance(message, AIMessage)
    assert message.content == expected


def _state(messages, active_workflow="fallback"):
    # route_node 用上一轮的 active_workflow 作为本轮 previous_workflow
    return {
        "messages": messages,
        "active_workflow": active_workflow,
        "previous_workflow": "fallback",
    }


def test_route_node_string_result_ends_graph(monkeypatch):
    events = _capture_traces(monkeypatch)
    calls = []

    async def fake_route(message, context):
        calls.append((message, context))
        return "您好，有什么可以帮您？"

    monkeypatch.setattr(
        orchestrator,
        "get_router",
        lambda: SimpleNamespace(aroute=fake_route),
    )

    command = asyncio.run(
        orchestrator.route_node(
            _state([HumanMessage("你好")], active_workflow="recommendation_plan")
        )
    )

    assert command.goto == END
    assert command.update["active_workflow"] == "chitchat"
    assert command.update["previous_workflow"] == "recommendation_plan"
    assert command.update["messages"][0].content == "您好，有什么可以帮您？"
    assert calls[0][0] == "你好"
    assert events[0]["data"]["title"] == "意图识别 · 闲聊"
    assert events[0]["data"]["durationMs"] >= 0


def test_route_node_routes_to_detected_intent(monkeypatch):
    events = _capture_traces(monkeypatch)
    async def fake_aroute(message, context):
        return RouteResult(intent="ticket", reason="进入ticket流程")

    monkeypatch.setattr(
        orchestrator,
        "get_router",
        lambda: SimpleNamespace(aroute=fake_aroute),
    )

    command = asyncio.run(
        orchestrator.route_node(_state([HumanMessage("要开工单")]))
    )

    assert command.goto == "ticket"
    assert "messages" not in command.update
    assert command.update["active_workflow"] == "ticket"
    assert command.update["previous_workflow"] == "fallback"
    assert events[0]["data"]["reason"] == "进入运维工单流程"
    assert events[0]["data"]["durationMs"] >= 0


def test_route_node_builds_context_from_previous_turn(monkeypatch):
    _capture_traces(monkeypatch)
    captured = {}

    async def fake_route(message, context):
        captured["message"] = message
        captured["context"] = context
        return RouteResult(intent="fallback", reason="无法判断")

    monkeypatch.setattr(
        orchestrator,
        "get_router",
        lambda: SimpleNamespace(aroute=fake_route),
    )

    asyncio.run(
        orchestrator.route_node(
            _state(
                [
                    HumanMessage("上轮问题"),
                    AIMessage("上轮回答"),
                    HumanMessage("本轮问题"),
                ],
                active_workflow="recommendation_plan",
            )
        )
    )

    assert captured["message"] == "本轮问题"
    assert "上轮对话工作流:recommendation_plan" in captured["context"]
    assert "上轮对话AI回复:上轮回答" in captured["context"]


def test_orchestrator_requests_tool_stream(monkeypatch):
    """父图必须在编译时注册 ToolCallTransformer，否则 v3 流拿不到工具 trace。"""
    from langgraph.graph import END, START, StateGraph
    from langgraph.prebuilt import ToolCallTransformer

    from app.agents.schemas import AgentState

    def make_stub():
        builder = StateGraph(AgentState)
        builder.add_node("noop", lambda state: {})
        builder.add_edge(START, "noop")
        builder.add_edge("noop", END)
        return builder.compile()

    async def fake_init_advisor():
        return make_stub()

    monkeypatch.setattr(orchestrator, "init_advisor", fake_init_advisor)
    monkeypatch.setattr(orchestrator, "init_chitchat_agent", make_stub)

    graph = asyncio.run(orchestrator.init_orchestrator(None))

    assert ToolCallTransformer in graph.stream_transformers
