"""两路召回的父块折叠、加权 RRF 融合与可选重排。"""

import asyncio
from dataclasses import dataclass
from typing import Iterable

from app.core.logging import get_logger

logger = get_logger(__name__)

DENSE = "dense"
SPARSE = "sparse"


@dataclass(frozen=True)
class ChannelHit:
    """某一路召回的一次命中；rank 从 0 开始。"""

    doc_id: int
    parent_id: str
    rank: int
    text: str = ""


@dataclass
class FusedCandidate:
    """折叠并融合后的父块候选。"""

    doc_id: int
    parent_id: str
    text: str
    channels: dict[str, int]  # 对外名次，从 1 开始
    score: float = 0.0


class FusionResults(list):
    """融合结果列表：保留 list 行为，并携带降级信息。"""

    def __init__(
        self,
        iterable: Iterable = (),
        *,
        fallback: bool = False,
        failed_channel: str | None = None,
    ) -> None:
        super().__init__(iterable)
        self.fallback = fallback
        self.failed_channel = failed_channel


def fold_channel_hits(hits: Iterable[ChannelHit]) -> list[ChannelHit]:
    """同一父块同路多子块只保留最小名次。"""
    best: dict[tuple[int, str], ChannelHit] = {}
    for hit in hits:
        key = (hit.doc_id, hit.parent_id)
        current = best.get(key)
        if current is None or hit.rank < current.rank:
            best[key] = hit
    return sorted(best.values(), key=lambda hit: (hit.rank, hit.doc_id, hit.parent_id))


def weighted_rrf(
    dense_hits: Iterable[ChannelHit],
    sparse_hits: Iterable[ChannelHit],
    *,
    dense_weight: float,
    sparse_weight: float,
    rrf_k: int,
) -> list[FusedCandidate]:
    """按 Σ weight/(k+rank+1) 融合；输入应为已折叠的各路命中。"""
    candidates: dict[tuple[int, str], FusedCandidate] = {}
    for channel, hits, weight in (
        (DENSE, dense_hits, dense_weight),
        (SPARSE, sparse_hits, sparse_weight),
    ):
        for hit in hits:
            key = (hit.doc_id, hit.parent_id)
            candidate = candidates.get(key)
            if candidate is None:
                candidate = FusedCandidate(
                    doc_id=hit.doc_id,
                    parent_id=hit.parent_id,
                    text=hit.text,
                    channels={},
                )
                candidates[key] = candidate
            candidate.channels[channel] = hit.rank + 1
            if weight > 0:
                candidate.score += weight / (rrf_k + hit.rank + 1)

    # 权重全 0 时没有任何正贡献，结果为空
    fused = [candidate for candidate in candidates.values() if candidate.score > 0]
    fused.sort(key=lambda candidate: (-candidate.score, candidate.doc_id, candidate.parent_id))
    return fused


async def rerank_candidates(
    query: str,
    candidates: list[FusedCandidate],
    *,
    model: str,
    api_key: str | None,
    timeout: float,
    enabled: bool = True,
) -> list[FusedCandidate]:
    """RRF 之后的可选重排；关闭、缺 Key 或失败时保持 RRF 顺序。"""
    if not enabled or len(candidates) <= 1:
        return candidates
    if not api_key:
        logger.warning("重排已启用但缺少 DASHSCOPE_API_KEY，保持 RRF 顺序")
        return candidates

    try:
        from dashscope import TextReRank  # 延迟导入，避免拖慢应用启动

        response = await asyncio.wait_for(
            asyncio.to_thread(
                TextReRank.call,
                model=model,
                query=query,
                documents=[candidate.text for candidate in candidates],
                top_n=len(candidates),
                api_key=api_key,
            ),
            timeout=timeout,
        )
        results = getattr(getattr(response, "output", None), "results", None)
        if not results:
            return candidates

        ranked: list[tuple[float, int]] = []
        for item in results:
            if isinstance(item, dict):
                index = item.get("index")
                relevance = item.get("relevance_score", 0.0)
            else:
                index = getattr(item, "index", None)
                relevance = getattr(item, "relevance_score", 0.0)
            if isinstance(index, int) and 0 <= index < len(candidates):
                ranked.append((float(relevance or 0.0), index))
        if not ranked:
            return candidates

        ranked.sort(key=lambda pair: pair[0], reverse=True)
        ordered = [candidates[index] for _, index in ranked]
        seen = {id(candidate) for candidate in ordered}
        ordered.extend(candidate for candidate in candidates if id(candidate) not in seen)
        return ordered
    except Exception:
        logger.exception("重排调用失败，保持 RRF 顺序")
        return candidates
