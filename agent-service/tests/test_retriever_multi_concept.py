import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.rag.retriever as retriever_module
from app.rag.retriever import MAX_CANDIDATE_POOL, ParentChunkRetriever


def _chunk(doc_id: int = 101, content: str = "正文"):
    return SimpleNamespace(
        id=uuid4(),
        doc_id=doc_id,
        content=content,
        rrf_channels={},
        rrf_score=0.0,
    )


def _retriever() -> ParentChunkRetriever:
    return ParentChunkRetriever(object())


@pytest.fixture
def captured_rerank(monkeypatch):
    calls = []

    async def fake_rerank(query, candidates, **kwargs):
        calls.append((query, list(candidates)))
        return list(candidates)

    monkeypatch.setattr(retriever_module, "rerank_candidates", fake_rerank)
    return calls


def test_multi_concept_runs_subqueries_concurrently(monkeypatch, captured_rerank):
    retriever = _retriever()
    shared = _chunk()
    state = {"active": 0, "max_active": 0}

    async def fake_retrieve(query, k, doc_id=0, **kwargs):
        state["active"] += 1
        state["max_active"] = max(state["max_active"], state["active"])
        try:
            await asyncio.sleep(0.02)
            return [shared, _chunk()]
        finally:
            state["active"] -= 1

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)

    result = asyncio.run(
        retriever.retrieve_multi_concept("检查冷却液；检查风扇", 5)
    )

    keys = [(chunk.doc_id, chunk.id) for chunk in result]
    assert state["max_active"] >= 2
    assert len(keys) == len(set(keys))
    assert sum(1 for chunk in result if chunk.id == shared.id) == 1


def test_single_concept_falls_back_to_retrieve(monkeypatch):
    retriever = _retriever()
    calls = []

    async def fake_retrieve(query, k, doc_id=0, **kwargs):
        calls.append((query, k))
        return [_chunk()]

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)

    result = asyncio.run(retriever.retrieve_multi_concept("单概念查询", 5))

    assert calls == [("单概念查询", 5)]
    assert len(result) == 1


def test_single_concept_failure_is_tolerated(monkeypatch, captured_rerank):
    retriever = _retriever()
    good = _chunk()

    async def fake_retrieve(query, k, doc_id=0, **kwargs):
        if query == "检查风扇":
            raise RuntimeError("boom")
        return [good]

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)

    result = asyncio.run(
        retriever.retrieve_multi_concept("检查冷却液；检查风扇", 5)
    )

    assert [chunk.id for chunk in result] == [good.id]
    assert result.fallback is True
    assert result.failed_channel == "concept_2"


def test_all_concept_failures_raise(monkeypatch, captured_rerank):
    retriever = _retriever()

    async def fake_retrieve(query, k, doc_id=0, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)

    with pytest.raises(RuntimeError):
        asyncio.run(
            retriever.retrieve_multi_concept("检查冷却液；检查风扇", 5)
        )


def test_low_ranked_concept_is_kept_in_top_k(monkeypatch):
    retriever = _retriever()
    chunk_a1, chunk_a2, chunk_b1 = _chunk(), _chunk(), _chunk()

    async def fake_retrieve(query, k, doc_id=0, **kwargs):
        if query == "检查冷却液":
            return [chunk_a1, chunk_a2]
        return [chunk_b1]

    async def fake_rerank(query, candidates, **kwargs):
        order = {
            str(chunk_a1.id): 0,
            str(chunk_a2.id): 1,
            str(chunk_b1.id): 2,
        }
        return sorted(candidates, key=lambda item: order.get(item.parent_id, 99))

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    monkeypatch.setattr(retriever_module, "rerank_candidates", fake_rerank)

    result = asyncio.run(
        retriever.retrieve_multi_concept("检查冷却液；检查风扇", 2)
    )

    assert [chunk.id for chunk in result] == [chunk_a1.id, chunk_b1.id]
    assert [chunk.rrf_score for chunk in result] == [2.0, 1.0]


def test_rerank_uses_original_query(monkeypatch, captured_rerank):
    retriever = _retriever()
    question = "检查冷却液；检查风扇"

    async def fake_retrieve(query, k, doc_id=0, **kwargs):
        return [_chunk()]

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)

    asyncio.run(retriever.retrieve_multi_concept(question, 5))

    assert captured_rerank[0][0] == question


def test_candidate_pool_is_capped(monkeypatch):
    retriever = _retriever()
    seen = {}

    async def fake_retrieve(query, k, doc_id=0, **kwargs):
        return [_chunk() for _ in range(50)]

    async def fake_rerank(query, candidates, **kwargs):
        seen["count"] = len(candidates)
        return list(candidates)

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    monkeypatch.setattr(retriever_module, "rerank_candidates", fake_rerank)

    result = asyncio.run(
        retriever.retrieve_multi_concept("检查冷却液；检查风扇", 5)
    )

    assert seen["count"] == MAX_CANDIDATE_POOL
    assert len(result) == 5


def test_retrieve_assembled_uses_multi_concept_by_default(monkeypatch):
    retriever = _retriever()
    calls = []

    async def fake_multi(query, k, doc_id=0, **kwargs):
        calls.append("multi")
        return []

    async def fake_single(query, k, doc_id=0, **kwargs):
        calls.append("single")
        return []

    monkeypatch.setattr(retriever, "retrieve_multi_concept", fake_multi)
    monkeypatch.setattr(retriever, "retrieve", fake_single)
    monkeypatch.setattr(
        retriever_module,
        "assemble_chunks",
        lambda chunks, ref_prefix="ref": "assembled",
    )

    assert asyncio.run(retriever.retrieve_assembled("q", 5)) == "assembled"
    assert calls[-1] == "multi"

    assert (
        asyncio.run(retriever.retrieve_assembled("q", 5, multi_concept=False))
        == "assembled"
    )
    assert calls[-1] == "single"
