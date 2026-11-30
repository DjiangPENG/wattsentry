from langchain_milvus import BM25BuiltInFunction, Milvus

from app.core.config import settings
from app.rag.embeddings import build_embeddings
from app.rag.pipeline import RAGPipeline
from app.rag.retriever import ParentChunkRetriever


# 1.初始化向量模型（本地 HuggingFace 模型，走 .env 里的 HF_ENDPOINT 镜像）
embeddings = build_embeddings()

# 2.初始化VectorStore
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

# 3.创建模块级Pipeline和Retriever：全应用共享一份
rag_pipeline = RAGPipeline(vector_store)
retriever = ParentChunkRetriever(vector_store)


def close_rag() -> None:
    """关闭RAG组件"""
    # 应用关闭时释放 Milvus 连接
    rag_pipeline.close()
    vector_store.client.close()

__all__ = ["rag_pipeline", "retriever", "close_rag"]
