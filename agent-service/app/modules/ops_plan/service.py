from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ops_plan.repository import OpsPlanRepository
from app.modules.ops_plan.schemas import OpsPlanCreate


class OpsPlanService:

    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = OpsPlanRepository(session)

    async def create_plan(self, user_id: int, data: OpsPlanCreate) -> UUID:
        # 方案主表 + 方案项必须在同一个事务里：要么全部成功，要么全部回滚
        try:
            plan = await self.repository.create(user_id=user_id, data=data)
            await self.session.commit()  # 到这里两条 INSERT 才真正落库
            return plan.id
        except Exception:
            await self.session.rollback()  # 任何一步失败都撤销，不留下半条方案
            raise
