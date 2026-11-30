from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rag.models import ParentChunk


class ParentChunkRepository:

    def __init__(self, session: AsyncSession):
        self.session = session

    async def delete_by_document(self, doc_id: int) -> None:
        # 重建一份文档的索引前，先清掉它旧的父块，避免重复
        await self.session.execute(
            delete(ParentChunk).where(
                ParentChunk.doc_id == doc_id
            )
        )

    def add_all(self, parent_chunks: list[ParentChunk]) -> None:
        # 批量挂到会话上，稍后由外层事务统一提交
        self.session.add_all(parent_chunks)

    async def query_by_ids(self, ids: list[str]) -> list[ParentChunk]:
        if not ids:
            return []
        result = await self.session.scalars(
            select(ParentChunk).where(ParentChunk.id.in_(ids))
        )
        return list(result.all())
