from typing import Any

from pydantic import BaseModel, Field
from dataclasses import dataclass

class OpsPlanItemCreate(BaseModel):
    """网优方案项"""

    # description 会出现在接口文档里，也帮助模型理解每个字段该填什么
    doc_id: int
    doc_name: str = Field(description="文档名称，用于方案展示")
    doc_type: str = Field(description="文档类型，用于方案展示")
    priority: int = Field(default=1, ge=1)  # ge=1：最小为 1
    recommendation_reason: str | None = None
    action: str | None = Field(default=None, description="建议动作")
    expected_effect: str | None = Field(default=None, description="预期效果")


class OpsPlanCreate(BaseModel):
    """网优方案"""

    plan_name: str = Field(min_length=1, max_length=120)
    scenario: str | None = Field(default=None, description="弱覆盖/高负荷/切换异常/干扰/故障处理")
    summary: str | None = None
    user_profile: dict[str, Any] = Field(default_factory=dict)
    items: list[OpsPlanItemCreate] = Field(min_length=1)  # 至少选一份文档

@dataclass(frozen=True)
class AgentContext:
    """WattSentry 储能运维助手 Agent 运行时上下文"""

    # frozen=True：上下文一旦创建不可修改，避免工具里误改用户身份
    user_id: int