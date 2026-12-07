from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator
from typing import Any, Literal

class ChatThreadTitleMixin(BaseModel):
    """标题字段的公共校验"""

    title: str

    @field_validator("title", mode="before")
    @classmethod
    def normalize_title(cls, value: object) -> object:
        # mode="before"：在类型/长度校验之前先跑，这里把首尾空格去掉
        # 非字符串交给后续类型校验处理，避免 None/数字直接抛 AttributeError
        if isinstance(value, str):
            return value.strip()
        return value


class ChatThreadCreate(ChatThreadTitleMixin):
    """创建会话请求"""

    # 请求体校验：标题 1~200 个字符，不传时默认「新会话」
    title: str = Field(default="新会话", min_length=1, max_length=200)


class ChatThreadRename(ChatThreadTitleMixin):
    """重命名会话请求：标题必填，避免漏传时被静默改成默认标题"""

    title: str = Field(min_length=1, max_length=200)


class ChatThreadResponse(BaseModel):
    """会话响应"""

    # 返回给前端的字段；时间用 datetime，FastAPI 会自动序列化成 ISO 字符串
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime

class TraceStep(BaseModel):
    """助手回答中的一条思考步骤"""

    id: str
    kind: Literal["intent", "tool"]
    title: str
    status: Literal["running", "done", "error"]
    params: dict[str, Any] | None = None
    summary: str | None = None
    reason: str | None = None
    durationMs: int | None = None
    toolName: str | None = None
    output: str | None = None
    outputTruncated: bool | None = None


class ChatMessageResponse(BaseModel):
    """历史消息"""

    # Literal 限定只能是这两个值：user（用户）或 assistant（AI）
    role: Literal["user", "assistant"]
    content: str
    additional_info: dict[str, Any] | None = None
    trace: list[TraceStep] | None = None


class ChatHistoryResponse(BaseModel):
    """会话历史响应"""

    thread_id: UUID
    messages: list[ChatMessageResponse]
    interrupt: list[dict[str, Any]] | None = None
