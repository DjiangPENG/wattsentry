from __future__ import annotations

import re

SPLIT_PATTERN = re.compile(r"[；;，,/／]")
MAX_CONCEPTS = 8
MIN_CONCEPT_CHARS = 2
_LEADING_REFERENCE = "这"


def split_query_concepts(query: str) -> list[str]:
    """把多概念查询拆成用于检索的片段。

    过滤后少于 2 个或多于 8 个片段时放弃拆分，返回原 query。
    """
    normalized = query.strip()
    if not normalized:
        return []

    fragments = [part.strip() for part in SPLIT_PATTERN.split(normalized)]
    concepts = [
        part
        for part in fragments
        if len(part) >= MIN_CONCEPT_CHARS and not part.startswith(_LEADING_REFERENCE)
    ]
    if len(concepts) < 2 or len(concepts) > MAX_CONCEPTS:
        return [normalized]
    return concepts


__all__ = ["split_query_concepts"]
