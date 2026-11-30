from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from decimal import Decimal
from app.modules.document.models import KnowledgeDoc


class DocumentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def find_by_id(self, doc_id: int) -> KnowledgeDoc | None:
        return await self.session.scalar(
            select(KnowledgeDoc).where(KnowledgeDoc.id == doc_id)
        )

    async def find_by_type(self, doc_type: str | None = None, ) -> list[KnowledgeDoc]:
        # 1.组装查询条件
        # 1.1.默认只查询active状态的文档
        conditions = [KnowledgeDoc.status == "active"]
        # 1.2.如果有doc_type，则添加doc_type过滤
        if doc_type:
            conditions.append(KnowledgeDoc.doc_type == doc_type)
        # 2.查询文档列表
        documents = await self.session.scalars(
            select(KnowledgeDoc)
            .where(*conditions)
            .order_by(KnowledgeDoc.id.asc())
        )
        return documents.all()

    async def list_candidates(
            self,
            doc_types: list[str],
            version_min: str | None = None,
            limit_per_type: int = 5,
    ) -> list[KnowledgeDoc]:
        documents: list[KnowledgeDoc] = []
        for doc_type in doc_types:
            # 先用条件列表把查询条件攒起来，再统一拼到 where() 里
            conditions = [
                KnowledgeDoc.status == "active",  # 只查有效文档
                KnowledgeDoc.doc_type == doc_type,  # 指定文档类型
            ]
            if version_min:
                conditions.append(KnowledgeDoc.version >= version_min)  # 可选：最低版本过滤

            stmt = (
                select(KnowledgeDoc)
                .where(*conditions)  # * 把条件列表展开成多个参数
                .order_by(KnowledgeDoc.id)
                .limit(limit_per_type)  # 每种类型最多取 limit_per_type 条
            )
            result = await self.session.scalars(stmt)
            documents.extend(result.all())

        return documents
