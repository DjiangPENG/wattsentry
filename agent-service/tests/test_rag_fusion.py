import asyncio
import functools
from typing import cast
from uuid import UUID, uuid4

import pytest
from langchain_core.documents import Document

from app.core.config import settings
from app.rag import fusion as fusion_module
from app.rag import retriever as retriever_module
from app.rag.fusion import (
    ChannelHit,
    FusedCandidate,
    FusionResults,
    fold_channel_hits,
    rerank_candidates,
    weighted_rrf,
)
from app.rag.models import ParentChunk
from app.rag.retriever import ParentChunkRetriever


def async_test(func):
    """不依赖 pytest-asyncio，把异步用例包成同步用例。"""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


class FakeEmbedding:
    async def aembed_query(self, query: str) -> list[float]:
        return [0.1, 0.2]


class FakeClient:
    def __init__(self, hits=None, errors=None):
        self.calls: list[dict] = []
        self._hits = hits or {}
        self._errors = errors or {}

    async def search(
        self,
        collection_name,
        data=None,
        anns_field=None,
        search_params=None,
        limit=10,
        filter="",
        output_fields=None,
        timeout=None,
    ):
        self.calls.append(
            {
                "collection_name": collection_name,
                "data": data,
                "anns_field": anns_field,
                "search_params": search_params,
                "limit": limit,
                "filter": filter,
            }
        )
        if anns_field in self._errors:
            raise self._errors[anns_field]
        rows = self._hits.get(anns_field, [])
        return [[{"entity": row} for row in rows]]


class FakeStore:
    collection_name = "test_docs"

    def __init__(self, client: FakeClient, documents=None):
        self.aclient = client
        self.embedding_func = FakeEmbedding()
        self._documents = documents or []

    async def asimilarity_search_with_score(self, **kwargs):
        return [(document, 0.0) for document in self._documents]


def hit(doc_id: int, parent_id: str, rank: int, text: str = "正文") -> ChannelHit:
    return ChannelHit(doc_id=doc_id, parent_id=parent_id, rank=rank, text=text)


def entity(doc_id: int, parent_id: str, text: str = "正文") -> dict:
    return {"doc_id": doc_id, "parent_id": parent_id, "text": text}


def parent(doc_id: int, parent_id: str) -> ParentChunk:
    return ParentChunk(
        id=UUID(parent_id),
        doc_id=doc_id,
        doc_name="demo.md",
        section_path=[],
        content="正文",
    )


@pytest.fixture(autouse=True)
def disable_rerank(monkeypatch):
    monkeypatch.setattr(settings.rag, "rrf_rerank_enabled", False)


@async_test
async def test_recall_methods_use_own_field_limit_and_expr():
    dense_parent = str(uuid4())
    sparse_parent = str(uuid4())
    client = FakeClient(
        {
            "dense": [entity(105, dense_parent)],
            "sparse": [entity(106, sparse_parent)],
        }
    )
    retriever = ParentChunkRetriever(FakeStore(client))

    await retriever.recall_dense("E-021", 7, "doc_id == 105")
    await retriever.recall_sparse("E-021", 9, "doc_id == 105")

    assert client.calls[0]["anns_field"] == "dense"
    assert client.calls[0]["limit"] == 7
    assert client.calls[0]["filter"] == "doc_id == 105"
    assert client.calls[0]["data"] == [[0.1, 0.2]]
    assert client.calls[1]["anns_field"] == "sparse"
    assert client.calls[1]["limit"] == 9
    assert client.calls[1]["filter"] == "doc_id == 105"
    assert client.calls[1]["data"] == ["E-021"]


@async_test
async def test_recall_limit_defaults_from_config():
    client = FakeClient()
    retriever = ParentChunkRetriever(FakeStore(client))

    await retriever.recall_dense("q")
    await retriever.recall_sparse("q")

    assert client.calls[0]["limit"] == settings.rag.recall_k["dense"] == 30
    assert client.calls[1]["limit"] == settings.rag.recall_k["sparse"] == 30


def test_recall_limit_priority_specific_over_general_over_config():
    assert ParentChunkRetriever._recall_limit("dense", 10, 20) == 20
    assert ParentChunkRetriever._recall_limit("dense", 10, None) == 10
    assert ParentChunkRetriever._recall_limit("dense", None, None) == 30


def test_fold_channel_hits_keeps_min_rank_and_dedupes():
    folded = fold_channel_hits(
        [
            hit(1, "p1", rank=3),
            hit(2, "p2", rank=1),
            hit(1, "p1", rank=0),
        ]
    )

    assert [(item.parent_id, item.rank) for item in folded] == [("p1", 0), ("p2", 1)]


def test_weighted_rrf_formula_and_channels():
    fused = weighted_rrf(
        [hit(1, "p1", 0), hit(2, "p2", 1)],
        [hit(1, "p1", 1)],
        dense_weight=1.0,
        sparse_weight=0.5,
        rrf_k=60,
    )

    p1 = next(item for item in fused if item.parent_id == "p1")
    assert p1.score == pytest.approx(1 / 61 + 0.5 / 62)
    assert p1.channels == {"dense": 1, "sparse": 2}
    assert fused[0].parent_id == "p1"


def test_weighted_rrf_equal_score_stable_sort():
    fused = weighted_rrf(
        [hit(2, "p2", 0)],
        [hit(1, "p1", 0)],
        dense_weight=0.5,
        sparse_weight=0.5,
        rrf_k=60,
    )

    assert [item.parent_id for item in fused] == ["p1", "p2"]


@async_test
async def test_zero_weights_still_send_both_requests_and_return_empty(monkeypatch):
    monkeypatch.setattr(settings.rag, "rrf_dense_weight", 0.0)
    dense_parent = str(uuid4())
    sparse_parent = str(uuid4())
    client = FakeClient(
        {
            "dense": [entity(102, dense_parent)],
            "sparse": [entity(105, sparse_parent)],
        }
    )
    retriever = ParentChunkRetriever(FakeStore(client))

    results = await retriever.retrieve(
        "E-021",
        5,
        fusion="rrf",
        sparse_weight=0,
    )

    assert [call["anns_field"] for call in client.calls] == ["dense", "sparse"]
    assert len(results) == 0


@async_test
async def test_sparse_disabled_sends_no_sparse_request(monkeypatch):
    monkeypatch.setattr(settings.rag, "rrf_sparse_enabled", False)
    dense_parent = str(uuid4())
    client = FakeClient({"dense": [entity(102, dense_parent)]})
    retriever = ParentChunkRetriever(FakeStore(client))

    async def fake_load(parent_ids):
        return [parent(102, dense_parent)]

    monkeypatch.setattr(retriever_module, "load_parent_chunks", fake_load)

    results = cast(FusionResults, await retriever.retrieve("E-021", 5, fusion="rrf"))

    assert [call["anns_field"] for call in client.calls] == ["dense"]
    assert len(results) == 1


@async_test
async def test_sparse_failure_falls_back(monkeypatch):
    dense_parent = str(uuid4())
    client = FakeClient(
        {"dense": [entity(102, dense_parent)]},
        errors={"sparse": RuntimeError("sparse down")},
    )
    retriever = ParentChunkRetriever(FakeStore(client))

    async def fake_load(parent_ids):
        return [parent(102, dense_parent)]

    monkeypatch.setattr(retriever_module, "load_parent_chunks", fake_load)

    results = cast(FusionResults, await retriever.retrieve("E-021", 5, fusion="rrf"))

    assert results.fallback is True
    assert results.failed_channel == "sparse"
    assert [item.doc_id for item in results] == [102]


@async_test
async def test_dense_failure_falls_back(monkeypatch):
    sparse_parent = str(uuid4())
    client = FakeClient(
        {"sparse": [entity(105, sparse_parent)]},
        errors={"dense": RuntimeError("dense down")},
    )
    retriever = ParentChunkRetriever(FakeStore(client))

    async def fake_load(parent_ids):
        return [parent(105, sparse_parent)]

    monkeypatch.setattr(retriever_module, "load_parent_chunks", fake_load)

    results = cast(FusionResults, await retriever.retrieve("E-021", 5, fusion="rrf"))

    assert results.fallback is True
    assert results.failed_channel == "dense"
    assert [item.doc_id for item in results] == [105]


@async_test
async def test_both_channels_fail_raises():
    client = FakeClient(
        errors={
            "dense": RuntimeError("dense down"),
            "sparse": RuntimeError("sparse down"),
        }
    )
    retriever = ParentChunkRetriever(FakeStore(client))

    with pytest.raises(RuntimeError):
        await retriever.retrieve("E-021", 5, fusion="rrf")


@async_test
async def test_function_mode_remains_default(monkeypatch):
    parent_id = str(uuid4())
    client = FakeClient()
    store = FakeStore(
        client,
        documents=[Document(page_content="x", metadata={"parent_id": parent_id})],
    )
    retriever = ParentChunkRetriever(store)

    async def fake_load(parent_ids):
        return [parent(102, parent_id)]

    monkeypatch.setattr(retriever_module, "load_parent_chunks", fake_load)

    results = cast(
        list[ParentChunk | None],
        await retriever.retrieve("E-021", 5),
    )

    assert client.calls == []
    assert [str(item.id) for item in results if item is not None] == [parent_id]


@async_test
async def test_rerank_disabled_or_missing_key_keeps_rrf_order():
    candidates = [
        FusedCandidate(1, "p1", "a", {"dense": 1}, 0.5),
        FusedCandidate(2, "p2", "b", {"sparse": 1}, 0.4),
    ]

    assert (
        await rerank_candidates(
            "q", candidates, model="m", api_key="key", timeout=1, enabled=False  # pragma: allowlist secret
        )
        == candidates
    )
    assert (
        await rerank_candidates(
            "q", candidates, model="m", api_key=None, timeout=1, enabled=True
        )
        == candidates
    )


@async_test
async def test_rerank_failure_keeps_rrf_order(monkeypatch):
    candidates = [
        FusedCandidate(1, "p1", "a", {"dense": 1}, 0.5),
        FusedCandidate(2, "p2", "b", {"sparse": 1}, 0.4),
    ]

    def boom(*args, **kwargs):
        raise RuntimeError("rerank down")

    monkeypatch.setattr(fusion_module.asyncio, "to_thread", boom)

    result = await rerank_candidates(
        "q", candidates, model="m", api_key="key", timeout=1, enabled=True  # pragma: allowlist secret
    )

    assert result == candidates
