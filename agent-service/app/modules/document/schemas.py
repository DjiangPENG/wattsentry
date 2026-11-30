from datetime import date
from pydantic import BaseModel, field_validator


class DocumentResponse(BaseModel):
    """网优文档响应结果"""

    # 以下字段就是接口返回给前端的 JSON 结构；str | None 表示该字段可能为 null
    id: int
    name: str
    doc_name: str
    doc_type: str
    source: str
    image_url: str | None
    description: str | None
    version: str | None
    updated_at: date | None
    applicable_scope: str | None
    highlights: list[str]
    status: str

    @field_validator("highlights", mode="before")
    @classmethod
    def normalize_highlights(cls, value: list[str] | None) -> list[str]:
        return value or []
