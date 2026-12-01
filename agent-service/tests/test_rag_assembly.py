import asyncio
import functools
import json
from dataclasses import dataclass, field

from app.rag import retriever as retriever_module
from app.rag.assembly import TRUNCATION_MARKER, AssemblyResult, assemble_chunks
from app.rag.retriever import ParentChunkRetriever


def async_test(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


class CharTokenizer:
    """按字符计数的假 tokenizer，便于精确控制预算。"""

    def encode(self, text: str, add_special_tokens: bool = False) -> list[str]:
        return list(text)

    def decode(self, token_ids: list[str], skip_special_tokens: bool = True) -> str:
        return "".join(token_ids)


@dataclass
class FakeChunk:
    id: str
    doc_id: int
    doc_name: str = "demo.md"
    section_path: list[str] = field(default_factory=lambda: ["第1章"])
    content: str = ""
    rrf_score: float | None = None


def test_deduplicates_same_parent():
    chunk = FakeChunk(id="p1", doc_id=101, content="hello", rrf_score=0.9)

    result = assemble_chunks([chunk, chunk], tokenizer=CharTokenizer())

    assert result.included_ids == ["p1"]
    assert len(result.sources) == 1


def test_sorts_by_rrf_score_desc():
    chunks = [
        FakeChunk(id="p1", doc_id=1, content="a", rrf_score=0.1),
        FakeChunk(id="p2", doc_id=2, content="b", rrf_score=0.9),
        FakeChunk(id="p3", doc_id=3, content="c", rrf_score=0.5),
    ]

    result = assemble_chunks(chunks, tokenizer=CharTokenizer())
    ordered_docs = [entry["doc_id"] for entry in result.sources.values()]

    assert ordered_docs == [2, 3, 1]


def test_preserves_order_without_scores():
    chunks = [
        FakeChunk(id="p3", doc_id=3, content="a"),
        FakeChunk(id="p1", doc_id=1, content="b"),
        FakeChunk(id="p2", doc_id=2, content="c"),
    ]

    result = assemble_chunks(chunks, tokenizer=CharTokenizer())
    ordered_docs = [entry["doc_id"] for entry in result.sources.values()]

    assert ordered_docs == [3, 1, 2]


def test_every_entry_has_source_line():
    chunks = [
        FakeChunk(id="p1", doc_id=101, content="a"),
        FakeChunk(id="p2", doc_id=102, content="b"),
    ]

    result = assemble_chunks(
        chunks,
        ref_prefix="ref-demo",
        tokenizer=CharTokenizer(),
    )

    payload = json.loads(result.text)
    assert list(payload) == ["ref-demo-001", "ref-demo-002"]
    for ref_id, entry in payload.items():
        assert entry["source"].startswith(f"[{ref_id}] 文档 ")
        assert entry["doc_name"] == "demo.md"


def test_truncates_to_budget_and_keeps_source_line():
    chunk = FakeChunk(id="p1", doc_id=101, content="x" * 2000)

    result = assemble_chunks(
        [chunk],
        ref_prefix="ref-demo",
        tokenizer=CharTokenizer(),
        max_tokens=300,
        reserve_tokens=0,
    )

    assert result.tokens <= result.budget == 300
    assert result.truncated_ids == ["p1"]
    entry = result.sources["ref-demo-001"]
    assert entry["truncated"] is True
    assert entry["source"].startswith("[ref-demo-001] 文档 101")
    assert entry["content"].endswith(TRUNCATION_MARKER)
    assert len(entry["content"]) < 2000


def test_skips_chunk_when_source_line_does_not_fit():
    chunk = FakeChunk(id="p1", doc_id=101, content="x" * 2000)

    result = assemble_chunks(
        [chunk],
        tokenizer=CharTokenizer(),
        max_tokens=5,
        reserve_tokens=0,
    )

    assert result.sources == {}
    assert result.included_ids == []
    assert result.tokens <= 5


@async_test
async def test_retrieve_assembled_returns_assembly_result(monkeypatch):
    retriever = ParentChunkRetriever(object())

    async def fake_retrieve(*args, **kwargs):
        return [FakeChunk(id="p1", doc_id=101, content="hello", rrf_score=0.9)]

    monkeypatch.setattr(retriever, "retrieve", fake_retrieve)
    monkeypatch.setattr(
        retriever_module,
        "assemble_chunks",
        lambda chunks, ref_prefix="ref": assemble_chunks(
            chunks,
            ref_prefix=ref_prefix,
            tokenizer=CharTokenizer(),
        ),
    )

    result = await retriever.retrieve_assembled("q", 5)

    assert isinstance(result, AssemblyResult)
    assert result.included_ids == ["p1"]
    assert "ref-001" in result.sources
