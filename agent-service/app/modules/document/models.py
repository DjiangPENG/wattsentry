from datetime import date
from decimal import Decimal

from sqlalchemy import ARRAY, BigInteger, Date, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, CreateAtMixin


class KnowledgeDoc(Base, CreateAtMixin):
    """运维文档"""

    __tablename__ = "documents"  # 对应 PostgreSQL 里的表名

    # Mapped[类型] 声明 Python 类型，mapped_column(...) 声明数据库列类型与约束
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    doc_name: Mapped[str] = mapped_column(String(300))
    doc_type: Mapped[str] = mapped_column(String(50))
    source: Mapped[str] = mapped_column(String(120))
    image_url: Mapped[str | None] = mapped_column(Text)  # 可空字段用 str | None
    description: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str | None] = mapped_column(String(50))
    updated_at: Mapped[date | None] = mapped_column(Date)
    applicable_scope: Mapped[str | None] = mapped_column(String(300))
    highlights: Mapped[list[str] | None] = mapped_column(ARRAY(Text))  # 字符串数组列
    status: Mapped[str] = mapped_column(
        String(30),
        default="active",  # ORM 插入时的默认值
        server_default="active",  # 数据库表结构里的默认值
    )
