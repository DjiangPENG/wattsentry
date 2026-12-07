from dataclasses import dataclass
from typing import Literal
from typing import Annotated, Any
from langchain.agents import AgentState as AgentBaseState
from langgraph.graph import MessagesState
from pydantic import BaseModel, Field

AdditionalInfo = dict[str, Any]  # 一条引用信息：{source_id, section_path, content...}
TraceStep = dict[str, Any]  # 一条思考过程：{id, kind, title, status, params, summary, reason}

@dataclass(frozen=True)
class AgentContext:
    """WattSentry 储能运维助手 Agent 运行时上下文"""

    # frozen=True：上下文一旦创建不可修改，避免工具里误改用户身份
    user_id: int

# 路由意图常量
# Literal 限定取值范围：路由结果只能是这五种之一，写错拼写会直接报错
Intent = Literal[
    "chitchat",
    "recommendation_plan",
    "ticket",
    "human_handoff",
    "fallback",
]


class RouteResult(BaseModel):
    """意图识别结果"""

    # with_structured_output 会按这个模型约束模型输出，保证拿到可解析的 intent/reason
    intent: Intent = Field(description="本轮消息应该进入的工作流")
    reason: str = Field(description="判断该意图的理由")


def merge_additional_info(
    left: dict[str, AdditionalInfo],
    right: dict[str, AdditionalInfo],
) -> dict[str, AdditionalInfo]:
    """按照AI消息id合并引用信息"""
    # 自定义 reducer：新引用并入旧字典，而不是整个覆盖
    if not left:
        return right or {}
    left.update(right or {})
    return left


def merge_trace_info(
    left: dict[str, list[TraceStep]],
    right: dict[str, list[TraceStep]],
) -> dict[str, list[TraceStep]]:
    """按照AI消息id合并思考过程"""
    if not left:
        return right or {}
    left.update(right or {})
    return left

class AdvisorState(AgentBaseState[Any]):
    """助手子 Agent 状态：在基础消息状态上增加引用与思考过程。"""

    additional_info: Annotated[
        dict[str, AdditionalInfo],
        merge_additional_info,
    ]
    trace_info: Annotated[
        dict[str, list[TraceStep]],
        merge_trace_info,
    ]


class AgentState(MessagesState):
    """网优助手主Graph状态"""

    active_workflow: Intent     # 本轮对话激活的工作流
    previous_workflow: Intent   # 上一轮对话激活的工作流
    clarify_answers: dict[str, str]  # 方案澄清回答，按问题 id 保存
    additional_info: Annotated[ # 记录AI回答中的引用来源信息
        dict[str, AdditionalInfo],
        merge_additional_info
    ]
    trace_info: Annotated[      # 记录AI回答中的思考过程
        dict[str, list[TraceStep]],
        merge_trace_info
    ]