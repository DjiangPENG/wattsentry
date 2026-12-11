"""构建 RAG 知识库：读取全部运维文档，解析、切分并写入 Milvus 与 PostgreSQL。

用法（项目根目录 agent-service 下）：
    .venv/bin/python scripts/ingest_rag.py
"""

import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
KB_DIR = PROJECT_ROOT / "data" / "raw" / "kb"
sys.path.insert(0, str(PROJECT_ROOT))

from langchain_milvus import BM25BuiltInFunction, Milvus

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.observability import shutdown_langfuse
from app.core.prompt_management import initialize_prompts
from app.infra.database import AsyncSessionFactory, close_database
from app.modules.document.service import DocumentService
from app.rag.embeddings import build_embeddings
from app.rag.pipeline import RAGPipeline

logger = get_logger(__name__)


def build_vector_store() -> Milvus:
    return Milvus(
        embedding_function=build_embeddings(),
        collection_name=settings.rag.collection,
        builtin_function=BM25BuiltInFunction(analyzer_params={"type": "chinese"}),
        vector_field=["dense", "sparse"],
        connection_args={"uri": settings.rag.milvus_url},
        auto_id=True,
    )


async def ingest_all() -> None:
    await initialize_prompts()
    pipeline = RAGPipeline(build_vector_store())
    try:
        async with AsyncSessionFactory() as session:
            documents = await DocumentService(session).list_documents()

        existing = [d for d in documents if (KB_DIR / d.doc_name).is_file()]
        missing = [d.doc_name for d in documents if not (KB_DIR / d.doc_name).is_file()]
        if missing:
            logger.warning(f"以下 {len(missing)} 个文档在 {KB_DIR} 中不存在，已跳过：")
            for name in missing:
                logger.warning(f"  - {name}")

        logger.info(f"待构建文档数：{len(existing)}")
        for index, document in enumerate(existing, start=1):
            logger.info(f"[{index}/{len(existing)}] 开始摄入：{document.doc_name}")
            await pipeline.ingest(document)
            logger.info(f"[{index}/{len(existing)}] 完成：{document.doc_name}")
    finally:
        pipeline.close()
        shutdown_langfuse()
        await close_database()


if __name__ == "__main__":
    configure_logging(settings.logging.level)
    asyncio.run(ingest_all())
