from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import User
from app.modules.chat_thread.models import ChatThread
from app.modules.ops_plan.models import OpsPlan


class ProfileRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, user_id: int) -> User | None:
        return await self.session.scalar(select(User).where(User.id == user_id))

    async def count_threads(self, user_id: int) -> int:
        total = await self.session.scalar(
            select(func.count()).select_from(ChatThread).where(ChatThread.user_id == user_id)
        )
        return int(total or 0)

    async def count_plans(self, user_id: int) -> int:
        total = await self.session.scalar(
            select(func.count()).select_from(OpsPlan).where(OpsPlan.user_id == user_id)
        )
        return int(total or 0)

    async def recent_threads(self, user_id: int, limit: int = 5) -> list[ChatThread]:
        result = await self.session.scalars(
            select(ChatThread)
            .where(ChatThread.user_id == user_id)
            .order_by(
                ChatThread.updated_at.desc(),
                ChatThread.created_at.desc(),
            )
            .limit(limit)
        )
        return list(result.all())

    async def email_taken(self, email: str, user_id: int) -> bool:
        existing = await self.session.scalar(
            select(User.id).where(User.email == email, User.id != user_id)
        )
        return existing is not None

    async def update_profile(
        self,
        user: User,
        display_name: str | None,
        email: str | None,
    ) -> None:
        if display_name is not None:
            user.display_name = display_name
        if email is not None and email != user.email:
            user.email = email
            # 新邮箱尚未验证，不能沿用旧邮箱的验证状态
            user.email_verified_at = None
