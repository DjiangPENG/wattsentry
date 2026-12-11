from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.constants import END, START
from langgraph.graph import StateGraph

from app.agents.schemas import AgentState
from app.core.config import settings
from app.core.logging import get_logger
from app.core.prompt_management import (
    CHITCHAT_PROMPT_NAME,
    get_prompt_text,
    prompt_model_metadata,
)

logger = get_logger(__name__)

MAX_COUNT = 2


class ChitchatState(AgentState):
    chitchat_count: int


class ChitChatWorkflow:

    def __init__(self):
        self.model = init_chat_model(
            settings.llm.chat_model,
            api_key=settings.llm.api_key,
            extra_body={"thinking": {"type": "disabled"}},
            metadata=prompt_model_metadata(CHITCHAT_PROMPT_NAME),
        )

    def chitchat(self, state: ChitchatState):
        count = state.get("chitchat_count", 0)
        if state.get("previous_workflow") != "chitchat":
            count = 0

        if count >= MAX_COUNT:
            logger.info("闲聊次数超过最大值，直接返回固定结果。")
            return {
                "messages": [
                    AIMessage("我主要协助处理 5G 网优资料、参数和故障处理咨询，请告诉我想了解的事项。")
                ]
            }

        logger.info(f"当前闲聊次数：{count}")
        response = self.model.invoke(
            [SystemMessage(get_prompt_text(CHITCHAT_PROMPT_NAME))] + state["messages"]
        )
        return {"messages": [response], "chitchat_count": count + 1}

    def build_chitchat_graph(self):
        builder = StateGraph(ChitchatState)
        builder.add_node("chitchat", self.chitchat)
        builder.add_edge(START, "chitchat")
        builder.add_edge("chitchat", END)
        return builder.compile(checkpointer=True)


def init_chitchat_agent():
    return ChitChatWorkflow().build_chitchat_graph()