from __future__ import annotations

import asyncio
from dataclasses import dataclass
from threading import Lock

from langchain_huggingface import HuggingFaceEmbeddings
from langchain_milvus import BM25BuiltInFunction, Milvus

from app.core.config import settings
from app.core.logging import get_logger
from app.rag.embeddings import build_embeddings
from app.rag.pipeline import RAGPipeline
from app.rag.retriever import ParentChunkRetriever

logger = get_logger(__name__)


@dataclass
class RAGRuntime:
    embeddings: HuggingFaceEmbeddings
    vector_store: Milvus
    pipeline: RAGPipeline
    retriever: ParentChunkRetriever

    def close(self) -> None:
        self.pipeline.close()
        self.vector_store.client.close()


_runtime: RAGRuntime | None = None
_lock = Lock()


def _build_runtime() -> RAGRuntime:
    # 向量模型和 Milvus 客户端都只在首次使用时创建
    embeddings = build_embeddings()
    vector_store = Milvus(
        embedding_function=embeddings,
        collection_name=settings.rag.collection,
        builtin_function=BM25BuiltInFunction(
            analyzer_params={"type": "chinese"}
        ),
        vector_field=["dense", "sparse"],  # 稠密 + 稀疏两路向量
        connection_args={"uri": settings.rag.milvus_url},
        auto_id=True,
    )
    return RAGRuntime(
        embeddings=embeddings,
        vector_store=vector_store,
        pipeline=RAGPipeline(vector_store),
        retriever=ParentChunkRetriever(vector_store),
    )


def get_rag() -> RAGRuntime:
    global _runtime
    if _runtime is None:
        with _lock:
            if _runtime is None:
                _runtime = _build_runtime()
    return _runtime


async def warmup_rag() -> bool:
    """在工作线程构建 runtime；失败只记录，首次检索会重试。"""
    try:
        await asyncio.to_thread(get_rag)
    except Exception:
        logger.exception("RAG 预热失败，首次检索时会重试")
        return False
    return True


def close_rag() -> None:
    global _runtime
    with _lock:
        runtime, _runtime = _runtime, None
    if runtime is not None:
        runtime.close()


__all__ = ["RAGRuntime", "get_rag", "warmup_rag", "close_rag"]
