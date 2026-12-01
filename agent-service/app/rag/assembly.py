"""检索结果装配：去重、排序、来源行、token 预算与按 token 边界截断。"""

import json
from dataclasses import dataclass
from typing import Any, Iterable, Protocol

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

TRUNCATION_MARKER = "…（已截断）"


class TokenizerLike(Protocol):
    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]: ...

    def decode(
        self,
        token_ids: list[int],
        skip_special_tokens: bool = True,
    ) -> str: ...


_tokenizer: TokenizerLike | None = None


def _default_tokenizer() -> TokenizerLike:
    global _tokenizer
    if _tokenizer is None:
        from transformers import AutoTokenizer

        _tokenizer = AutoTokenizer.from_pretrained(settings.rag.embedding_model)
    return _tokenizer


def _count_tokens(tokenizer: TokenizerLike, text: str) -> int:
    return len(tokenizer.encode(text, add_special_tokens=False))


@dataclass
class AssemblyResult:
    text: str
    sources: dict[str, dict[str, Any]]
    tokens: int
    budget: int
    included_ids: list[str]
    truncated_ids: list[str]


def _source_line(ref_id: str, chunk: Any) -> str:
    parts = [f"[{ref_id}] 文档 {chunk.doc_id}", chunk.doc_name]
    section_path = list(getattr(chunk, "section_path", None) or [])
    if section_path:
        parts.append(" / ".join(section_path))
    return " · ".join(part for part in parts if part)


def _entry(
    ref_id: str,
    chunk: Any,
    content: str,
    truncated: bool,
) -> dict[str, Any]:
    return {
        "source": _source_line(ref_id, chunk),
        "doc_id": chunk.doc_id,
        "doc_name": chunk.doc_name,
        "section_path": list(getattr(chunk, "section_path", None) or []),
        "content": content,
        "truncated": truncated,
    }


def _serialize(sources: dict[str, dict[str, Any]]) -> str:
    return json.dumps(sources, ensure_ascii=False, separators=(",", ":"))


def _unique_chunks(chunks: Iterable[Any]) -> list[Any]:
    seen: set[tuple[int, str]] = set()
    unique: list[Any] = []
    for chunk in chunks:
        if chunk is None:
            continue
        key = (chunk.doc_id, str(chunk.id))
        if key in seen:
            continue
        seen.add(key)
        unique.append(chunk)
    return unique


def _sort_chunks(chunks: list[Any]) -> list[Any]:
    scores = [getattr(chunk, "rrf_score", None) for chunk in chunks]
    if chunks and all(score is not None for score in scores):
        return sorted(
            chunks,
            key=lambda chunk: (
                -float(chunk.rrf_score),
                chunk.doc_id,
                str(chunk.id),
            ),
        )
    return chunks


def _fit_truncated(
    tokenizer: TokenizerLike,
    chunk: Any,
    ref_id: str,
    budget: int,
    current: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    token_ids = tokenizer.encode(chunk.content or "", add_special_tokens=False)
    low, high = 0, len(token_ids)
    best: dict[str, Any] | None = None

    while low <= high:
        middle = (low + high) // 2
        content = tokenizer.decode(
            token_ids[:middle],
            skip_special_tokens=True,
        ) + TRUNCATION_MARKER
        entry = _entry(ref_id, chunk, content, True)
        candidate = {**current, ref_id: entry}
        if _count_tokens(tokenizer, _serialize(candidate)) <= budget:
            best = entry
            low = middle + 1
        else:
            high = middle - 1
    return best


def assemble_chunks(
    chunks: Iterable[Any],
    ref_prefix: str = "ref",
    *,
    tokenizer: TokenizerLike | None = None,
    max_tokens: int | None = None,
    reserve_tokens: int | None = None,
) -> AssemblyResult:
    """去重、排序、加来源行，并按 token 预算截断。"""
    tokenizer = tokenizer or _default_tokenizer()
    max_tokens = settings.rag.max_tokens if max_tokens is None else max_tokens
    reserve_tokens = (
        settings.rag.reserve_tokens if reserve_tokens is None else reserve_tokens
    )
    budget = max(0, max_tokens - reserve_tokens)

    ordered = _sort_chunks(_unique_chunks(chunks))
    sources: dict[str, dict[str, Any]] = {}
    included_ids: list[str] = []
    truncated_ids: list[str] = []

    for chunk in ordered:
        ref_id = f"{ref_prefix}-{len(included_ids) + 1:03d}"
        full_entry = _entry(ref_id, chunk, chunk.content or "", False)
        if _count_tokens(tokenizer, _serialize({**sources, ref_id: full_entry})) <= budget:
            sources[ref_id] = full_entry
            included_ids.append(str(chunk.id))
            continue

        truncated_entry = _fit_truncated(
            tokenizer,
            chunk,
            ref_id,
            budget,
            sources,
        )
        if truncated_entry is None:
            continue
        sources[ref_id] = truncated_entry
        included_ids.append(str(chunk.id))
        truncated_ids.append(str(chunk.id))

    text = _serialize(sources) if sources else "{}"
    return AssemblyResult(
        text=text,
        sources=sources,
        tokens=_count_tokens(tokenizer, text),
        budget=budget,
        included_ids=included_ids,
        truncated_ids=truncated_ids,
    )
