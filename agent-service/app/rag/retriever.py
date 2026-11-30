from langchain_milvus import Milvus
from pymilvus import Function, FunctionType

from app.infra.database import AsyncSessionFactory
from app.rag.models import ParentChunk
from app.rag.repository import ParentChunkRepository
from app.core.logging import get_logger
logger = get_logger(__name__)


def create_cross_encoder_ranker(query: str) -> Function:
    """milvus的reranker function，这里采用ali的重排模型"""
    # 把用户问题作为重排依据，让 Milvus 在召回后按相关性重新排序
    return Function(
        name="dashscope_semantic_ranker",
        input_field_names=["text"],
        function_type=FunctionType.RERANK,
        params={
            "reranker": "model",
            "provider": "ali",
            "model_name": "gte-rerank-v2",
            "queries": [query],
            "max_client_batch_size": 20,
        },
    )


class ParentChunkRetriever:

    def __init__(self, vector_store: Milvus):
        self._vector_store = vector_store
        logger.info("RAG Retriever 初始化完成✅️")

    async def retrieve(self, query: str, k: int, doc_id: int = 0) -> list[ParentChunk | None] | list[ParentChunk]:
        # 1.在指定文档内混合检索并重排，得到子块
        child_chunks = await self._vector_store.asimilarity_search(
            query=query,
            k=k,
            fetch_k=25,  # 先多召回一些候选，再重排
            expr=f"doc_id == {doc_id}" if doc_id else "",  # 只在这份文档内检索
            reranker=create_cross_encoder_ranker(query),
        )

        # 2.提取parent_id，并按照召回顺序去重
        parent_ids = list(
            dict.fromkeys(  # 用dict.fromkeys对parent_id滤重
                child.metadata["parent_id"] for child in child_chunks
            )
        )
        if not parent_ids:
            return []

        # 3.根据parent_id批量查询父块
        async with AsyncSessionFactory() as session:
            repository = ParentChunkRepository(session)
            parent_chunks = await repository.query_by_ids(parent_ids)

        # 4.按照子块召回顺序组装父文档

        # 4.1.先组装dict[parent_id, parent_chunk]
        parent_chunk_map = {
            str(parent.id): parent
            for parent in parent_chunks
        }
        # 4.2.按照召回的parent_ids顺序遍历，再到dict中拿到parent
        return [
            parent_chunk_map.get(parent_id)  # 推导式的结果
            for parent_id in parent_ids  # 推导式数据来源
        ]
