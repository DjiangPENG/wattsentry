from sqlalchemy.ext.asyncio import AsyncSession
from decimal import Decimal
from app.modules.document.models import KnowledgeDoc
from app.modules.document.repository import DocumentRepository


class DocumentService:
    # Service 层：负责业务逻辑，数据库访问交给 Repository
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repository = DocumentRepository(session)  # 把同一个会话传给 Repository

    async def get_document(self, doc_id: int) -> KnowledgeDoc | None:
        return await self.repository.find_by_id(doc_id)

    async def list_documents(self, doc_type: str | None = None) -> list[KnowledgeDoc]:
        # doc_type 为 None 时查全部类型；有值时按类型过滤（过滤逻辑在 Repository 里）
        return await self.repository.find_by_type(doc_type)

    async def list_candidates(
            self,
            doc_types: list[str],
            version_min: str | None = None,
            limit_per_type: int = 5,
    ) -> list[KnowledgeDoc]:
        return await self.repository.list_candidates(
            doc_types=doc_types,
            version_min=version_min,
            limit_per_type=limit_per_type,
        )