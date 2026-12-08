import re
from threading import Lock
from typing import Literal, cast

from langchain.chat_models import init_chat_model
from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.schemas import RouteResult
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


# 意图识别提示词：把五类意图的边界写给模型看
SYSTEM_PROMPT = """
你是网络运维知识平台网优助手的意图识别节点，请判断用户消息应该交给哪个工作流。

intent只能从以下选项中选择：
- recommendation_plan：运维文档咨询、文档条目、运维推荐、方案管理和咨询咨询
- ticket：提交工单、运维工单责任、运维工单材料、运维工单流程和运维工单进度
- human_handoff：投诉、高风险问题或用户明确要求人工服务
- chitchat：与运维业务无关的普通聊天
- fallback：无法判断用户意图
""".strip()

# 意图路由：先规则、后模型。规则能接住的寒暄不必浪费一次模型调用
class IntentRouter:

    def __init__(self) -> None:
        model = init_chat_model(
            model=settings.llm.chat_model,
            model_provider="deepseek",
            api_key=settings.llm.api_key,
            extra_body={"thinking": {"type": "disabled"}},
        )
        # 结构化输出：模型最终返回 RouteResult 对象；nostream 表示不参与流式输出
        self.route_model = model.with_structured_output(RouteResult).with_config(
            {"tags": ["nostream"]}
        )

    def route(
        self,
        message: str,
        context: str
    ) -> RouteResult | str:
        # 1.简单寒暄优先使用规则处理
        social_intent = match_social_intent(message)
        if social_intent:
            response = response_by_social_intent(social_intent)
            if response is not None:
                return response

        # 2.非寒暄消息，交给模型识别
        try:
            result = self.route_model.invoke(self._route_messages(message, context))
            logger.info("模型意图识别完成", route_result=result)
            return result
        except Exception:
            # 模型调用失败时兜底到 fallback，避免整个请求报错
            logger.exception("模型意图识别失败")
            return RouteResult(
                intent="fallback",
                reason="模型意图识别失败",
            )

    async def aroute(
        self,
        message: str,
        context: str,
    ) -> RouteResult | str:
        # 规则匹配保持同步，模型调用异步执行，避免占用默认线程池
        social_intent = match_social_intent(message)
        if social_intent:
            response = response_by_social_intent(social_intent)
            if response is not None:
                return response

        try:
            result = await self.route_model.ainvoke(
                self._route_messages(message, context)
            )
            logger.info("模型意图识别完成", route_result=result)
            return result
        except Exception:
            logger.exception("模型意图识别失败")
            return RouteResult(
                intent="fallback",
                reason="模型意图识别失败",
            )

    @staticmethod
    def _route_messages(message: str, context: str) -> list[SystemMessage | HumanMessage]:
        return [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(f"历史对话信息：{context}\n用户本轮消息：{message}\n"),
        ]

# 基于规则的识别是否为寒暄

# 寒暄类型枚举
SocialIntent = Literal["greeting", "thanks", "goodbye"]
# 寒暄的匹配规则
SOCIAL_PATTERNS: dict[SocialIntent, tuple[str, ...]] = {
    "greeting": (
        r"(你|您)?好(呀|啊|哦)?",
        r"嗨",
        r"哈喽",
        r"hello",
        r"hi",
        r"在吗",
    ),
    "thanks": (
        r"谢谢(你|您)?",
        r"多谢(你|您)?",
        r"感谢(你|您)?",
        r"辛苦了",
    ),
    "goodbye": (
        r"再见",
        r"拜拜",
        r"先这样",
        r"没事了",
    ),
}
# 寒暄的固定回复
SOCIAL_RESPONSES = {
    "greeting": "您好，我是您的网优助手，可以帮您咨询文档、推荐方案或办理运维工单。",
    "thanks": "不客气，后续有运维问题可以随时问我。",
    "goodbye": "好的，后续需要帮助时随时联系我。",
}

def normalize_message(message: str) -> str:
    """格式化消息，去掉无效字符"""

    # 去掉空白和标点、统一小写，避免「你好！」和「你好」匹配结果不同
    return re.sub(r"[\s，。！？、,.!?~～]", "", message).lower()


def match_social_intent(message: str) -> SocialIntent | None:
    """基于规则匹配的路由"""

    normalized = normalize_message(message)
    for intent, patterns in SOCIAL_PATTERNS.items():
        # fullmatch：整句必须完全匹配某个模式，防止「谢谢你帮我查工单」被误判成寒暄
        if any(re.fullmatch(pattern, normalized) for pattern in patterns):
            return cast(SocialIntent, intent)
    return None

def response_by_social_intent(intent: SocialIntent):
    """根据规则识别出的意图返回固定回复"""

    return SOCIAL_RESPONSES.get(intent)


_router: IntentRouter | None = None
_router_lock = Lock()


def get_router() -> IntentRouter:
    global _router
    if _router is None:
        with _router_lock:
            if _router is None:
                _router = IntentRouter()
    return _router


__all__ = [
    "IntentRouter",
    "get_router",
    "match_social_intent",
    "normalize_message",
    "response_by_social_intent",
]
