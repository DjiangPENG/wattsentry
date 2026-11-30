from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ops_plan.models import OpsPlan, OpsPlanItem
from app.modules.ops_plan.schemas import OpsPlanCreate


class OpsPlanRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, user_id: int, data: OpsPlanCreate) -> OpsPlan:
        # 1.先建方案主表对象（此时只是内存对象，还没写库）
        plan = OpsPlan(
            user_id=user_id,
            plan_name=data.plan_name,
            scenario=data.scenario,
            summary=data.summary,
            user_profile=data.user_profile,
            item_count=len(data.items),
            status="draft",
        )
        self.session.add(plan)
        await self.session.flush()  # flush 立即执行 INSERT，拿到数据库生成的 plan.id

        # 2.再建方案项：每条都带上刚拿到的 plan_id
        items = [
            OpsPlanItem(
                plan_id=plan.id,
                doc_id=item.doc_id,
                priority=item.priority,
                recommendation_reason=item.recommendation_reason,
                action=item.action,
                expected_effect=item.expected_effect,
                status="draft",
            )
            for item in data.items
        ]
        self.session.add_all(items)
        return plan  # 是否真正提交由 Service 层决定
