import asyncio

from langchain_milvus import Milvus
from pymilvus import Function, FunctionType

from app.core.config import settings
from app.core.logging import get_logger
from app.infra.database import AsyncSessionFactory
from app.rag.assembly import AssemblyResult, assemble_chunks
from app.rag.fusion import (
    DENSE,
    SPARSE,
    ChannelHit,
    FusedCandidate,
    FusionResults,
    fold_channel_hits,
    rerank_candidates,
    weighted_rrf,
)
from app.rag.models import ParentChunk
from app.rag.query_concepts import split_query_concepts
from app.rag.repository import ParentChunkRepository

logger = get_logger(__name__)

DENSE_FIELD = "dense"
SPARSE_FIELD = "sparse"
DENSE_SEARCH_PARAMS = {"metric_type": "L2"}
SPARSE_SEARCH_PARAMS = {"metric_type": "BM25"}
OUTPUT_FIELDS = ["text", "doc_id", "parent_id"]
MAX_CANDIDATE_POOL = 40


def normalize_query_concurrency(value: int) -> int:
    """并发上限必须至少为 1，避免 0 或负数把检索永久堵死。"""
    return max(1, value)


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


async def load_parent_chunks(parent_ids: list[str]) -> list[ParentChunk]:
    """按父块 ID 从 PostgreSQL 读取父块；测试可替换此函数。"""
    async with AsyncSessionFactory() as session:
        repository = ParentChunkRepository(session)
        return await repository.query_by_ids(parent_ids)


class ParentChunkRetriever:

    def __init__(
        self,
        vector_store: Milvus,
        query_concurrency: int | None = None,
    ):
        self._vector_store = vector_store
        concurrency = (
            settings.rag.query_concurrency
            if query_concurrency is None
            else query_concurrency
        )
        self._query_semaphore = asyncio.Semaphore(
            normalize_query_concurrency(concurrency)
        )
        logger.info("RAG Retriever 初始化完成✅️")

    async def retrieve(
        self,
        query: str,
        k: int,
        doc_id: int = 0,
        *,
        fusion: str = "function",
        recall_k: int | None = None,
        recall_k_dense: int | None = None,
        recall_k_sparse: int | None = None,
        sparse_weight: float | None = None,
        rrf_k: int | None = None,
    ) -> list[ParentChunk | None] | FusionResults:
        if fusion == "function":
            return await self._retrieve_function(query, k, doc_id)
        if fusion != "rrf":
            raise ValueError(f"未知 fusion 模式: {fusion}")
        return await self._retrieve_rrf(
            query,
            k,
            doc_id,
            recall_k=recall_k,
            recall_k_dense=recall_k_dense,
            recall_k_sparse=recall_k_sparse,
            sparse_weight=sparse_weight,
            rrf_k=rrf_k,
        )

    async def retrieve_multi_concept(
        self,
        query: str,
        k: int,
        doc_id: int = 0,
        *,
        fusion: str = "function",
        recall_k: int | None = None,
        recall_k_dense: int | None = None,
        recall_k_sparse: int | None = None,
        sparse_weight: float | None = None,
        rrf_k: int | None = None,
    ) -> list[ParentChunk | None] | FusionResults:
        """按概念拆分查询，并发检索并保证每个概念至少一条进入 top-k。"""
        concepts = split_query_concepts(query)
        if len(concepts) < 2:
            return await self.retrieve(
                query,
                k,
                doc_id,
                fusion=fusion,
                recall_k=recall_k,
                recall_k_dense=recall_k_dense,
                recall_k_sparse=recall_k_sparse,
                sparse_weight=sparse_weight,
                rrf_k=rrf_k,
            )

        outcomes = await asyncio.gather(
            *(
                self.retrieve(
                    concept,
                    k,
                    doc_id,
                    fusion=fusion,
                    recall_k=recall_k,
                    recall_k_dense=recall_k_dense,
                    recall_k_sparse=recall_k_sparse,
                    sparse_weight=sparse_weight,
                    rrf_k=rrf_k,
                )
                for concept in concepts
            ),
            return_exceptions=True,
        )

        failed: list[int] = []
        failures: list[BaseException] = []
        per_concept_keys: list[list[tuple[int, str]]] = []
        chunks_by_key: dict[tuple[int, str], ParentChunk] = {}
        fallback = False
        fallback_channel: str | None = None

        for index, outcome in enumerate(outcomes):
            if isinstance(outcome, BaseException):
                failed.append(index)
                failures.append(outcome)
                per_concept_keys.append([])
                logger.warning(
                    f"多概念检索失败: concept={index + 1}, error={outcome!r}"
                )
                continue

            keys: list[tuple[int, str]] = []
            for chunk in outcome:
                if chunk is None:
                    continue
                key = (chunk.doc_id, str(chunk.id))
                chunks_by_key.setdefault(key, chunk)
                keys.append(key)
            per_concept_keys.append(keys)
            fallback = fallback or bool(getattr(outcome, "fallback", False))
            if fallback_channel is None:
                fallback_channel = getattr(outcome, "failed_channel", None)

        if not chunks_by_key:
            if len(failed) == len(concepts):
                raise failures[0]
            return FusionResults(
                fallback=bool(failed),
                failed_channel=fallback_channel,
            )

        merged_keys = self._interleave_concept_keys(per_concept_keys)
        candidates = [
            FusedCandidate(
                doc_id=key[0],
                parent_id=key[1],
                text=chunks_by_key[key].content or "",
                channels=dict(
                    getattr(chunks_by_key[key], "rrf_channels", {}) or {}
                ),
                score=float(
                    getattr(chunks_by_key[key], "rrf_score", 0.0) or 0.0
                ),
            )
            for key in merged_keys
        ]
        reranked = await rerank_candidates(
            query,
            candidates,
            model=settings.rag.rrf_rerank_model,
            api_key=settings.rag.dashscope_api_key or None,
            timeout=settings.rag.retrieve_timeout,
            enabled=settings.rag.rrf_rerank_enabled,
        )
        reranked_keys = [
            (candidate.doc_id, candidate.parent_id) for candidate in reranked
        ]
        final_keys = self._select_with_concept_coverage(
            reranked_keys,
            per_concept_keys,
            k,
        )
        final = [chunks_by_key[key] for key in final_keys]
        for rank, chunk in enumerate(final):
            # 装配阶段按 rrf_score 排序；写入最终顺序分，避免保底结果被打乱
            chunk.rrf_score = float(len(final) - rank)

        return FusionResults(
            final,
            fallback=fallback or bool(failed),
            failed_channel=(
                f"concept_{failed[0] + 1}" if failed else fallback_channel
            ),
        )

    @staticmethod
    def _interleave_concept_keys(
        per_concept_keys: list[list[tuple[int, str]]],
    ) -> list[tuple[int, str]]:
        merged: list[tuple[int, str]] = []
        seen: set[tuple[int, str]] = set()
        if not per_concept_keys:
            return merged

        max_length = max(len(keys) for keys in per_concept_keys)
        for rank in range(max_length):
            for keys in per_concept_keys:
                if rank >= len(keys):
                    continue
                key = keys[rank]
                if key in seen:
                    continue
                seen.add(key)
                merged.append(key)
                if len(merged) >= MAX_CANDIDATE_POOL:
                    return merged
        return merged

    @staticmethod
    def _select_with_concept_coverage(
        reranked_keys: list[tuple[int, str]],
        per_concept_keys: list[list[tuple[int, str]]],
        k: int,
    ) -> list[tuple[int, str]]:
        reranked_set = set(reranked_keys)
        selected: list[tuple[int, str]] = []
        selected_set: set[tuple[int, str]] = set()

        for keys in per_concept_keys:
            available = [key for key in keys if key in reranked_set]
            if not available:
                continue
            if any(key in selected_set for key in available):
                continue
            for key in reranked_keys:
                if key in available:
                    selected.append(key)
                    selected_set.add(key)
                    break
            if len(selected) >= k:
                return selected

        for key in reranked_keys:
            if key in selected_set:
                continue
            selected.append(key)
            selected_set.add(key)
            if len(selected) >= k:
                break
        return selected

    async def retrieve_assembled(
        self,
        query: str,
        k: int,
        doc_id: int = 0,
        *,
        ref_prefix: str = "ref",
        fusion: str = "function",
        multi_concept: bool = True,
        **kwargs,
    ) -> AssemblyResult:
        """检索后装配成受 token 预算约束的模型上下文。"""
        retrieve = self.retrieve_multi_concept if multi_concept else self.retrieve
        chunks = await retrieve(
            query,
            k,
            doc_id,
            fusion=fusion,
            **kwargs,
        )
        return assemble_chunks(chunks, ref_prefix=ref_prefix)

    async def _retrieve_function(
        self,
        query: str,
        k: int,
        doc_id: int,
    ) -> list[ParentChunk | None]:
        # 1.在指定文档内混合检索并重排，得到子块及其重排分数
        # 该调用内部会执行 query embedding，信号量在这里限制并发编码数
        async with self._query_semaphore:
            child_hits = await self._vector_store.asimilarity_search_with_score(
                query=query,
                k=k,
                fetch_k=25,  # 先多召回一些候选，再重排
                expr=f"doc_id == {doc_id}" if doc_id else "",  # 只在这份文档内检索
                reranker=create_cross_encoder_ranker(query),
            )

        # 2.提取parent_id，并按照召回顺序去重；同一父块取最高子块分
        parent_ids: list[str] = []
        parent_scores: dict[str, float] = {}
        for child, score in child_hits:
            parent_id = child.metadata["parent_id"]
            if parent_id not in parent_scores:
                parent_ids.append(parent_id)
                parent_scores[parent_id] = float(score)
            else:
                parent_scores[parent_id] = max(
                    parent_scores[parent_id], float(score)
                )

        parents = await self._load_ordered(parent_ids)
        for chunk in parents:
            if chunk is not None:
                chunk.score = parent_scores.get(str(chunk.id))
        return parents

    async def _retrieve_rrf(
        self,
        query: str,
        k: int,
        doc_id: int,
        *,
        recall_k: int | None,
        recall_k_dense: int | None,
        recall_k_sparse: int | None,
        sparse_weight: float | None,
        rrf_k: int | None,
    ) -> FusionResults:
        expr = f"doc_id == {doc_id}" if doc_id else ""
        dense_limit = self._recall_limit(DENSE, recall_k, recall_k_dense)
        sparse_limit = self._recall_limit(SPARSE, recall_k, recall_k_sparse)
        weight_sparse = (
            settings.rag.rrf_sparse_weight if sparse_weight is None else sparse_weight
        )
        fusion_k = settings.rag.rrf_k if rrf_k is None else rrf_k

        channels = [DENSE]
        coroutines = [self.recall_dense(query, dense_limit, expr)]
        if settings.rag.rrf_sparse_enabled:
            channels.append(SPARSE)
            coroutines.append(self.recall_sparse(query, sparse_limit, expr))

        outcomes = await asyncio.gather(*coroutines, return_exceptions=True)
        dense_hits: list[ChannelHit] = []
        sparse_hits: list[ChannelHit] = []
        failed: list[str] = []
        failures: list[BaseException] = []
        for channel, outcome in zip(channels, outcomes):
            if isinstance(outcome, BaseException):
                failed.append(channel)
                failures.append(outcome)
                logger.warning(f"{channel} 路召回失败: {outcome!r}")
                continue
            if channel == DENSE:
                dense_hits = outcome
            else:
                sparse_hits = outcome

        # 两路都失败时没有可回退的结果，向上抛
        if failed and len(failed) == len(channels):
            raise failures[0]

        candidates = weighted_rrf(
            fold_channel_hits(dense_hits),
            fold_channel_hits(sparse_hits),
            dense_weight=settings.rag.rrf_dense_weight,
            sparse_weight=weight_sparse,
            rrf_k=fusion_k,
        )
        candidates = await rerank_candidates(
            query,
            candidates,
            model=settings.rag.rrf_rerank_model,
            api_key=settings.rag.dashscope_api_key or None,
            timeout=settings.rag.retrieve_timeout,
            enabled=settings.rag.rrf_rerank_enabled,
        )
        candidates = candidates[:k]

        failed_channel = failed[0] if failed else None
        if not candidates:
            return FusionResults(
                fallback=bool(failed),
                failed_channel=failed_channel,
            )

        parent_ids = [candidate.parent_id for candidate in candidates]
        parent_chunks = await load_parent_chunks(parent_ids)
        parent_map = {str(parent.id): parent for parent in parent_chunks}

        fused = FusionResults(
            fallback=bool(failed),
            failed_channel=failed_channel,
        )
        for candidate in candidates:
            parent = parent_map.get(candidate.parent_id)
            if parent is None:
                continue
            parent.rrf_channels = candidate.channels
            parent.rrf_score = candidate.score
            fused.append(parent)
        return fused

    async def recall_dense(
        self,
        query: str,
        limit: int | None = None,
        expr: str = "",
    ) -> list[ChannelHit]:
        limit = settings.rag.recall_k[DENSE] if limit is None else limit
        embedding_func = self._vector_store.embedding_func
        if isinstance(embedding_func, list):
            embedding_func = embedding_func[0]
        async with self._query_semaphore:
            vector = await embedding_func.aembed_query(query)
        return await self._search_channel(
            DENSE_FIELD,
            vector,
            DENSE_SEARCH_PARAMS,
            limit,
            expr,
        )

    async def recall_sparse(
        self,
        query: str,
        limit: int | None = None,
        expr: str = "",
    ) -> list[ChannelHit]:
        limit = settings.rag.recall_k[SPARSE] if limit is None else limit
        return await self._search_channel(
            SPARSE_FIELD,
            query,
            SPARSE_SEARCH_PARAMS,
            limit,
            expr,
        )

    async def _search_channel(
        self,
        field: str,
        data,
        search_params: dict,
        limit: int,
        expr: str,
    ) -> list[ChannelHit]:
        # 单通道检索必须走底层 client：多向量 wrapper 的搜索接口不接受 anns_field
        results = await self._vector_store.aclient.search(
            self._vector_store.collection_name,
            data=[data],
            anns_field=field,
            search_params=search_params,
            limit=limit,
            filter=expr,
            output_fields=OUTPUT_FIELDS,
            timeout=settings.rag.retrieve_timeout,
        )
        if not results:
            return []
        hits: list[ChannelHit] = []
        for rank, item in enumerate(results[0]):
            entity = item.get("entity") or {}
            doc_id = entity.get("doc_id")
            parent_id = entity.get("parent_id")
            if doc_id is None or parent_id is None:
                continue
            hits.append(
                ChannelHit(
                    doc_id=int(doc_id),
                    parent_id=str(parent_id),
                    rank=rank,
                    text=entity.get("text") or "",
                )
            )
        return hits

    @staticmethod
    def _recall_limit(
        channel: str,
        recall_k: int | None,
        specific: int | None,
    ) -> int:
        if specific is not None:
            return specific
        if recall_k is not None:
            return recall_k
        return settings.rag.recall_k[channel]

    async def _load_ordered(
        self,
        parent_ids: list[str],
    ) -> list[ParentChunk | None]:
        if not parent_ids:
            return []
        parent_chunks = await load_parent_chunks(parent_ids)
        parent_map = {str(parent.id): parent for parent in parent_chunks}
        return [parent_map.get(parent_id) for parent_id in parent_ids]
