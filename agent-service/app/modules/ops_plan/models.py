from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, CreateAtMixin, UpdateAtMixin


class OpsPlan(Base, CreateAtMixin, UpdateAtMixin):
    """网优方案"""

    __tablename__ = "ops_plans"
    __table_args__ = (
        # 空值不参与唯一约束，手工创建的方案不受影响
        Index(
            "uk_ops_plans_idempotency_key",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    user_id: Mapped[int] = mapped_column(BigInteger)  # 方案属于哪个用户
    plan_name: Mapped[str] = mapped_column(String(120))
    scenario: Mapped[str | None] = mapped_column(String(120))  # 场景：弱覆盖/高负荷/切换异常等
    summary: Mapped[str | None] = mapped_column(Text)
    user_profile: Mapped[dict[str, Any]] = mapped_column(
        JSONB,  # PostgreSQL 的 JSONB：直接存一个字典，查询也方便
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    item_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="draft",  # draft 草稿，后续可扩展为已确认等状态
        server_default="draft",
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(80))


class OpsPlanItem(Base, CreateAtMixin, UpdateAtMixin):
    """网优方案项"""

    __tablename__ = "ops_plan_items"

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    plan_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        # 外键指向方案表；方案删除时，方案项跟着级联删除
        ForeignKey("ops_plans.id", ondelete="CASCADE"),
    )
    doc_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("documents.id"),  # 每一项都引用一份真实的运维文档
    )
    priority: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default="1",
    )
    recommendation_reason: Mapped[str | None] = mapped_column(Text)  # 为什么推荐这份文档
    action: Mapped[str | None] = mapped_column(Text)  # 建议动作
    expected_effect: Mapped[str | None] = mapped_column(Text)  # 预期效果
    status: Mapped[str] = mapped_column(
        String(30),
        default="draft",
        server_default="draft",
    )
