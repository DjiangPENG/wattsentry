from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import User


class UserRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.scalar(select(User).where(User.id == user_id))

    async def get_by_username(self, username: str) -> User | None:
        # 登录标识大小写不敏感；username 已由请求模型 trim + NFKC 规范化
        return await self.session.scalar(
            select(User).where(func.lower(User.username) == username.lower())
        )

    async def get_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email))

    async def add(self, user: User) -> None:
        self.session.add(user)
        await self.session.flush()
