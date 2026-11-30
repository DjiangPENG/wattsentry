from uuid import UUID, uuid4

from sqlalchemy import BigInteger, String
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, CreateAtMixin, UpdateAtMixin


class ChatThread(Base, CreateAtMixin, UpdateAtMixin):
    """客服会话"""

    __tablename__ = "chat_threads"

    # 会话 id 用 UUID：由程序生成，前端拿到就能用，不会暴露自增 id 的规律
    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),  # PostgreSQL 的 uuid 类型，映射成 Python 的 UUID 对象
        primary_key=True,
        default=uuid4,  # 插入时自动生成一个新的 UUID
    )
    user_id: Mapped[int] = mapped_column(BigInteger)  # 会话属于哪个用户
    title: Mapped[str] = mapped_column(
        String(200),
        default="新会话",  # ORM 层默认值
        server_default="新会话",  # 数据库表结构里的默认值
    )
