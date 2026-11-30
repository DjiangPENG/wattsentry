import os

from app.core.config import settings

# huggingface_hub 在导入时就读取 HF_ENDPOINT，必须赶在 langchain_huggingface 之前设置
if settings.rag.hf_endpoint:
    os.environ.setdefault("HF_ENDPOINT", settings.rag.hf_endpoint)

from langchain_huggingface import HuggingFaceEmbeddings  # noqa: E402


def build_embeddings() -> HuggingFaceEmbeddings:
    return HuggingFaceEmbeddings(
        model_name=settings.rag.embedding_model,
        model_kwargs={"device": settings.rag.embedding_device},
        # 4GB 显存跑 0.6B 模型，批次必须压小，否则批量入库时 OOM
        encode_kwargs={"normalize_embeddings": True, "batch_size": 8},
        # Qwen3-Embedding 的检索指令只加在 query 侧，入库侧保持原文
        query_encode_kwargs={
            "normalize_embeddings": True,
            "batch_size": 8,
            "prompt_name": "query",
        },
    )
