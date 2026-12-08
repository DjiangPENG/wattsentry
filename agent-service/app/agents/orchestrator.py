import time

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolCallTransformer
from langgraph.types import Command
from app.agents.advisor import init_advisor
from app.agents.clarify import clarify_node, needs_clarification
from app.agents.schemas import AgentState, AgentContext
from .intent_router import get_router
from app.agents.chitchat import init_chitchat_agent

INTENT_LABELS = {
    "chitchat": "闲聊",
    "recommendation_plan": "推荐方案",
    "ticket": "运维工单",
    "human_handoff": "转人工",
    "fallback": "兜底",
}

# 一、定义节点

# 1.路由节点
def _sanitize_reason(reason: str) -> str:
    """把路由理由里的内部工作流标识替换成用户可读名称。"""
    for intent, label in INTENT_LABELS.items():
        reason = reason.replace(intent, label)
    return reason


def _emit_intent_trace(intent: str, reason: str, duration_ms: int) -> None:
    """把意图识别结果作为思考过程推给前端。"""
    get_stream_writer()(
        {
            "type": "trace",
            "data": {
                "id": "intent",
                "kind": "intent",
                "title": f"意图识别 · {INTENT_LABELS.get(intent, intent)}",
                "status": "done",
                "reason": _sanitize_reason(reason),
                "durationMs": duration_ms,
            },
        }
    )


async def route_node(
    state: AgentState,
) -> Command:
    """意图识别节点，后续再完善"""
    # 1.获取active_workflow，也就是上一轮会话的工作流
    previous_workflow = state.get("active_workflow", "")
    # 2.获取上轮AI消息
    previous_ai_message = find_previous_ai_message(state['messages'])
    message_text = state['messages'][-1].text or ""
    # 3.拼接上下文
    context = f"上轮对话工作流:{previous_workflow}\n上轮对话AI回复:{previous_ai_message}"
    # 4.意图识别（异步调用，避免占用检索共用的默认线程池）
    started = time.monotonic()
    result = await get_router().aroute(message_text, context)
    duration_ms = int((time.monotonic() - started) * 1000)

    # 4.1.返回str，说明是寒暄，直接返回固定回复，跳至END
    if isinstance(result, str):
        _emit_intent_trace(
            "chitchat",
            "寒暄消息，直接回复，不进入业务工作流",
            duration_ms,
        )
        return Command(
            update={
                "messages": [AIMessage(content=result)],
                "previous_workflow": previous_workflow,
                "active_workflow": "chitchat",
            },
            goto=END,
        )

    # 4.2.返回RouteResult，记录上轮工作流、本轮工作流
    _emit_intent_trace(result.intent, result.reason, duration_ms)
    target = result.intent
    if result.intent == "recommendation_plan" and needs_clarification(
        message_text,
        state,
    ):
        target = "clarify"
    return Command(
        update={
            "previous_workflow": previous_workflow,
            "active_workflow": result.intent
        },
        goto=target,
    )

def find_previous_ai_message(messages: list[BaseMessage]) -> str:
    """查找本轮用户消息之前最近一条可展示的AI回复"""

    for message in reversed(messages[:-1]):
        # 跳过非AIMessage
        if not isinstance(message, AIMessage):
            continue
        # 跳过工具消息
        if message.tool_calls:
            continue
        # 如果是正常AIMessage，直接返回
        if message.text:
            return message.text
    # 如果是空消息
    return ""

# 2.闲聊节点
async def chitchat_node(state: AgentState) -> dict:
    return {"messages": [AIMessage("你好，今天想聊点什么？")]}


# 3.运维推荐节点
async def recommendation_node(state: AgentState) -> dict:
    return {"messages": [AIMessage("运维推荐工作流暂未接入。")]}


# 4.运维工单节点
async def ticket_node(state: AgentState) -> dict:
    return {"messages": [AIMessage("运维工单工作流暂未接入。")]}


# 5.人工节点
def human_handoff_node(state: AgentState) -> dict:
    return {"messages": [AIMessage("已记录转人工请求，后续可接入人工客服系统。")]}


# 6.fallback节点
def fallback_node(state: AgentState) -> dict:
    return {"messages": [AIMessage("我还不能确定你的需求，请说明是想咨询运维、推荐方案还是办理运维工单。")]}

# 二、定义主Graph
async def init_orchestrator(
    checkpointer: AsyncPostgresSaver,
):
    # recommendation_plan 节点是完整的子 Agent
    builder = StateGraph(
        AgentState,
        context_schema=AgentContext,
    )
    builder.add_node("route", route_node)
    builder.add_node("clarify", clarify_node)
    builder.add_node("chitchat", init_chitchat_agent())
    builder.add_node("recommendation_plan", await init_advisor())
    builder.add_node("ticket", ticket_node)
    builder.add_node("human_handoff", human_handoff_node)
    builder.add_node("fallback", fallback_node)

    builder.add_edge(START, "route")
    builder.add_edge("clarify", "recommendation_plan")
    builder.add_edge("chitchat", END)
    builder.add_edge("recommendation_plan", END)
    builder.add_edge("ticket", END)
    builder.add_edge("human_handoff", END)
    builder.add_edge("fallback", END)

    # v3 流的 stream_mode 由顶层 transformers 决定；子图里注册的
    # ToolCallTransformer 不会让父图请求 tools 通道，工具 trace 会丢失。
    return builder.compile(
        checkpointer=checkpointer,
        transformers=[ToolCallTransformer],
    )
