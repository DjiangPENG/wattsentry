from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ChatRequest(BaseModel):
    """基础对话请求"""

    # 一次请求要么带 message（新消息），要么带 decision（回应某个 interrupt）
    thread_id: UUID
    message: str | None = Field(default=None, min_length=1)
    decision: dict[str, Any] | None = Field(  # {interrupt_id: value}
        default=None,
        description="中断恢复映射，键为中断 id，值为该中断的恢复内容",
    )

    @model_validator(mode="after")
    def validate_message_or_decision(self):
        if not self.message and not self.decision:
            raise ValueError("message 和 decision 至少提供一个")
        return self


class SuggestionRequest(BaseModel):
    """对话建议请求"""

    thread_id: UUID


class SuggestionResponse(BaseModel):
    """对话建议响应；null 表示当前没有可展示的建议"""

    suggestion: str | None = None

