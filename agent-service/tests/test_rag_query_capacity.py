import asyncio
import json
import threading
from types import SimpleNamespace

import app.agents.tools as tools
import app.rag.retriever as retriever_module
import app.rag.runtime as runtime_module
from app.core.config import settings
from app.rag.retriever import ParentChunkRetriever, normalize_query_concurrency


def test_rag_capacity_defaults_keep_lazy_startup():
    assert settings.rag.warmup_on_startup is False
    assert settings.rag.query_concurrency == 2


def test_query_concurrency_is_normalized_to_at_least_one():
    assert normalize_query_concurrency(0) == 1
    assert normalize_query_concurrency(-3) == 1
    assert normalize_query_concurrency(1) == 1
    assert normalize_query_concurrency(4) == 4


def test_warmup_rag_returns_true_on_success(monkeypatch):
    monkeypatch.setattr(runtime_module, "get_rag", lambda: object())

    assert asyncio.run(runtime_module.warmup_rag()) is True


def test_warmup_rag_swallows_failure(monkeypatch):
    def boom():
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(runtime_module, "get_rag", boom)

    assert asyncio.run(runtime_module.warmup_rag()) is False


class _FakeRetriever:
    async def retrieve_assembled(self, query, k, doc_id, *, ref_prefix):
        return SimpleNamespace(sources={}, text="{}")


class _FakeRuntime:
    retriever = _FakeRetriever()


def test_retrieval_gets_runtime_in_worker_thread(monkeypatch):
    threads = []

    def fake_get_rag():
        threads.append(threading.current_thread())
        return _FakeRuntime()

    monkeypatch.setattr(runtime_module, "get_rag", fake_get_rag)

    result = asyncio.run(
        tools.retrieve_document_chunks.coroutine("电池簇压差")
    )

    assert json.loads(result) == {"empty": True}
    assert threads
    assert threads[0] is not threading.main_thread()


class _ConcurrencyProbeVectorStore:
    def __init__(self, delay: float = 0.02):
        self.delay = delay
        self.active = 0
        self.peak = 0

    async def asimilarity_search_with_score(self, **kwargs):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.delay)
        finally:
            self.active -= 1
        return []


def test_retrieve_function_respects_query_concurrency():
    store = _ConcurrencyProbeVectorStore()
    retriever = ParentChunkRetriever(store, query_concurrency=2)

    async def run():
        await asyncio.gather(
            *(retriever._retrieve_function("q", 5, 0) for _ in range(4))
        )

    asyncio.run(run())

    assert store.peak <= 2


def _parent_chunk(parent_id: str, doc_id: int = 1):
    return SimpleNamespace(
        id=parent_id,
        doc_id=doc_id,
        content=f"content-{parent_id}",
        rrf_channels={},
        rrf_score=0.0,
    )


def test_multi_concept_shares_query_semaphore(monkeypatch):
    store = _ConcurrencyProbeVectorStore()
    retriever = ParentChunkRetriever(store, query_concurrency=2)
    parents = {
        f"p-{index}": _parent_chunk(f"p-{index}", index)
        for index in range(1, 4)
    }

    async def fake_search(**kwargs):
        store.active += 1
        store.peak = max(store.peak, store.active)
        try:
            await asyncio.sleep(store.delay)
            index = kwargs["query"].rsplit("-", 1)[-1]
            return [
                (
                    SimpleNamespace(metadata={"parent_id": f"p-{index}"}),
                    0.9,
                )
            ]
        finally:
            store.active -= 1

    async def fake_load(parent_ids):
        return [parents[parent_id] for parent_id in parent_ids if parent_id in parents]

    async def fake_rerank(query, candidates, **kwargs):
        return list(candidates)

    store.asimilarity_search_with_score = fake_search
    monkeypatch.setattr(retriever_module, "load_parent_chunks", fake_load)
    monkeypatch.setattr(retriever_module, "rerank_candidates", fake_rerank)

    result = asyncio.run(
        retriever.retrieve_multi_concept("概念-1；概念-2；概念-3", 3)
    )

    assert store.peak <= 2
    assert {chunk.id for chunk in result} == set(parents)
