from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ops_plan.repository import OpsPlanRepository
from app.modules.ops_plan.schemas import OpsPlanCreate


class OpsPlanService:

    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = OpsPlanRepository(session)

    async def create_plan(
        self,
        user_id: int,
        data: OpsPlanCreate,
        *,
        idempotency_key: str | None = None,
    ) -> UUID:
        # 重复执行同一确认时直接返回首次结果
        if idempotency_key:
            existing = await self.repository.find_by_idempotency_key(
                idempotency_key
            )
            if existing is not None:
                return existing.id

        # 方案主表 + 方案项必须在同一个事务里：要么全部成功，要么全部回滚
        try:
            plan = await self.repository.create(
                user_id=user_id,
                data=data,
                idempotency_key=idempotency_key,
            )
            await self.session.commit()  # 到这里两条 INSERT 才真正落库
            return plan.id
        except IntegrityError:
            await self.session.rollback()
            # 并发插入撞上唯一约束时，另一个请求已经写入了同一确认的方案
            if idempotency_key:
                existing = await self.repository.find_by_idempotency_key(
                    idempotency_key
                )
                if existing is not None:
                    return existing.id
            raise
        except Exception:
            await self.session.rollback()  # 任何一步失败都撤销，不留下半条方案
            raise
