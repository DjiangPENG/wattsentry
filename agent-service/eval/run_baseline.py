"""只跑检索层的评测基线：读取 questions.json，输出 top-k 父块与 hit@k。"""

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain_milvus import BM25BuiltInFunction, Milvus

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings  # noqa: E402
from app.rag.embeddings import build_embeddings  # noqa: E402
from app.rag.retriever import ParentChunkRetriever  # noqa: E402

DEFAULT_K = 5
DEFAULT_D1 = PROJECT_ROOT / "eval" / "baseline.json"
RERANKER_MODEL = "gte-rerank-v2"


def load_questions(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = data.get("questions")
    if not isinstance(questions, list):
        raise ValueError("questions.json 缺少 questions 列表")

    ids = [item.get("id") for item in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("questions.json 存在重复 id")

    answerable = [item for item in questions if item.get("type") == "answerable"]
    refusal = [item for item in questions if item.get("type") == "refusal"]
    if len(answerable) + len(refusal) != len(questions):
        raise ValueError("questions.json 存在未知的 type")

    for item in answerable:
        if not item.get("doc_ids") or not item.get("gold_parent_ids"):
            raise ValueError(f"{item.get('id')} 可答题缺少 doc_ids 或 gold_parent_ids")
    for item in refusal:
        if not item.get("expected_behavior"):
            raise ValueError(f"{item.get('id')} 拒答题缺少 expected_behavior")
        if item.get("gold_parent_ids"):
            raise ValueError(f"{item.get('id')} 拒答题不应有 gold_parent_ids")

    declared = (data.get("total"), data.get("answerable"), data.get("refusal"))
    actual = (len(questions), len(answerable), len(refusal))
    if declared != actual:
        raise ValueError(f"顶层计数 {declared} 与实际 {actual} 不一致")

    return {
        "questions": questions,
        "answerable": answerable,
        "refusal": refusal,
    }


def load_d1(path: Path) -> dict[str, dict]:
    if not path.exists():
        print(f"警告：找不到 D1 基线 {path}，跳过一致性检查")
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {item["id"]: item for item in data.get("results", [])}


def build_vector_store() -> Milvus:
    return Milvus(
        embedding_function=build_embeddings(),
        collection_name=settings.rag.collection,
        builtin_function=BM25BuiltInFunction(analyzer_params={"type": "chinese"}),
        vector_field=["dense", "sparse"],
        connection_args={"uri": settings.rag.milvus_url},
        auto_id=True,
    )


def resolve_fusion(args: argparse.Namespace) -> tuple[str, float | None]:
    """dense 是 rrf 的快捷方式：只让 dense 计分。"""
    if args.fusion == "dense":
        return "rrf", 0.0
    if args.fusion == "rrf":
        return "rrf", args.sparse_weight
    return "function", args.sparse_weight


def resolved_params(args: argparse.Namespace, sparse_weight: float | None) -> dict:
    recall_dense = args.recall_k_dense
    if recall_dense is None:
        recall_dense = args.recall_k
    if recall_dense is None:
        recall_dense = settings.rag.recall_k["dense"]

    recall_sparse = args.recall_k_sparse
    if recall_sparse is None:
        recall_sparse = args.recall_k
    if recall_sparse is None:
        recall_sparse = settings.rag.recall_k["sparse"]

    if sparse_weight is None:
        sparse_weight = settings.rag.rrf_sparse_weight

    rrf_k = args.rrf_k
    if rrf_k is None:
        rrf_k = settings.rag.rrf_k

    return {
        "recall_k": {"dense": recall_dense, "sparse": recall_sparse},
        "sparse_weight": sparse_weight,
        "rrf_k": rrf_k,
    }


async def retrieve_parents(
    retriever: ParentChunkRetriever,
    question: str,
    args: argparse.Namespace,
    retrieval_fusion: str,
    sparse_weight: float | None,
) -> tuple[list[dict], bool, str | None]:
    chunks = await retriever.retrieve(
        question,
        args.k,
        0,
        fusion=retrieval_fusion,
        recall_k=args.recall_k,
        recall_k_dense=args.recall_k_dense,
        recall_k_sparse=args.recall_k_sparse,
        sparse_weight=sparse_weight,
        rrf_k=args.rrf_k,
    )

    parents: list[dict] = []
    for chunk in chunks:
        if chunk is None:
            continue
        item = {
            "parent_id": str(chunk.id),
            "doc_id": chunk.doc_id,
            "chars": len(chunk.content or ""),
        }
        channels = getattr(chunk, "rrf_channels", None)
        if channels:
            item["rrf_channels"] = channels
        parents.append(item)

    fallback = bool(getattr(chunks, "fallback", False))
    failed_channel = getattr(chunks, "failed_channel", None)
    return parents, fallback, failed_channel


async def evaluate_once(
    retriever: ParentChunkRetriever,
    bundle: dict,
    args: argparse.Namespace,
    retrieval_fusion: str,
    sparse_weight: float | None,
    run_label: int,
) -> tuple[list[dict], int]:
    results: list[dict] = []
    hit_count = 0
    prefix = f"[run {run_label}/{args.repeat}] " if args.repeat > 1 else ""

    for index, question in enumerate(bundle["questions"], start=1):
        started = time.perf_counter()
        parents, fallback, failed_channel = await retrieve_parents(
            retriever,
            question["question"],
            args,
            retrieval_fusion,
            sparse_weight,
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        entry = {
            "id": question["id"],
            "type": question["type"],
            "question": question["question"],
            "doc_ids": question.get("doc_ids", []),
            "top_k": parents,
            "fallback": fallback,
            "failed_channel": failed_channel,
            "elapsed_ms": elapsed_ms,
            "chars": sum(parent["chars"] for parent in parents),
        }
        if question["type"] == "answerable":
            gold = set(question["gold_parent_ids"])
            retrieved = [item["parent_id"] for item in parents]
            hit = bool(gold & set(retrieved))
            hit_rank = next(
                (
                    rank
                    for rank, parent_id in enumerate(retrieved, start=1)
                    if parent_id in gold
                ),
                None,
            )
            entry.update(
                {
                    "gold_parent_ids": question["gold_parent_ids"],
                    "hit": hit,
                    "hit_rank": hit_rank,
                }
            )
            hit_count += int(hit)
        else:
            entry.update(
                {
                    "expected_behavior": question["expected_behavior"],
                    "hit": None,
                    "hit_rank": None,
                }
            )
        results.append(entry)
        print(
            f"{prefix}[{index}/{len(bundle['questions'])}] {question['id']} "
            f"parents={len(parents)} hit={entry['hit']}"
            + (" fallback=" + str(failed_channel) if fallback else "")
        )
    return results, hit_count


def compare_runs(
    runs: list[tuple[list[dict], int]],
    answerable: list[dict],
) -> list[dict]:
    by_run = [{item["id"]: item for item in results} for results, _ in runs]
    unstable: list[dict] = []
    for question in answerable:
        question_id = question["id"]
        rows = [run.get(question_id) for run in by_run]
        if any(row is None for row in rows):
            continue
        hits = [bool(row.get("hit")) for row in rows]
        tops = [tuple(item["parent_id"] for item in row["top_k"]) for row in rows]
        if len(set(hits)) > 1 or len(set(tops)) > 1:
            unstable.append(
                {
                    "id": question_id,
                    "hits": hits,
                    "top_k_equal": len(set(tops)) == 1,
                }
            )
    return unstable


def function_mismatches(
    results: list[dict],
    d1: dict[str, dict],
    k: int,
    strict: bool = False,
) -> list[tuple[str, object, object]]:
    mismatches: list[tuple[str, object, object]] = []
    for item in results:
        if item.get("type") != "answerable":
            continue
        base = d1.get(item["id"])
        if base is None:
            continue
        if strict:
            expected = [
                parent.get("parent_id")
                for parent in base.get("top_k", [])
            ][:k]
            actual = [parent.get("parent_id") for parent in item["top_k"]][:k]
            if expected != actual:
                mismatches.append((item["id"], expected, actual))
        elif bool(item.get("hit")) != bool(base.get("hit")) or item.get(
            "hit_rank"
        ) != base.get("hit_rank"):
            mismatches.append(
                (
                    item["id"],
                    {"hit": base.get("hit"), "hit_rank": base.get("hit_rank")},
                    {"hit": item.get("hit"), "hit_rank": item.get("hit_rank")},
                )
            )
    return mismatches


def d1_hit_count(d1: dict[str, dict]) -> int:
    return sum(
        1
        for item in d1.values()
        if item.get("type") == "answerable" and item.get("hit")
    )


async def run(args: argparse.Namespace) -> int:
    bundle = load_questions(args.questions)
    if args.validate_only:
        print(
            "questions: "
            f"{len(bundle['questions'])} = answerable {len(bundle['answerable'])} "
            f"+ refusal {len(bundle['refusal'])}"
        )
        return 0

    d1 = load_d1(args.d1)
    retrieval_fusion, sparse_weight = resolve_fusion(args)
    params = resolved_params(args, sparse_weight)
    vector_store = build_vector_store()
    retriever = ParentChunkRetriever(vector_store)
    runs: list[tuple[list[dict], int]] = []
    try:
        for run_label in range(1, args.repeat + 1):
            runs.append(
                await evaluate_once(
                    retriever,
                    bundle,
                    args,
                    retrieval_fusion,
                    sparse_weight,
                    run_label,
                )
            )
    finally:
        vector_store.client.close()

    primary_results, primary_hits = runs[0]
    answerable_count = len(bundle["answerable"])
    repeat_summaries = [
        {
            "hit": hit_count,
            "hit_rate": round(hit_count / answerable_count, 4)
            if answerable_count
            else 0.0,
        }
        for _, hit_count in runs
    ]
    unstable = compare_runs(runs, bundle["answerable"])
    stable = len({hit_count for _, hit_count in runs}) == 1 and not unstable

    hit_rate = primary_hits / answerable_count if answerable_count else 0.0
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "collection": settings.rag.collection,
        "fusion": args.fusion,
        "retrieval_fusion": retrieval_fusion,
        "k": args.k,
        "repeat": args.repeat,
        "strict_d1": args.strict_d1,
        "stable": stable,
        "repeat_summaries": repeat_summaries,
        "unstable_questions": unstable,
        "recall_k": params["recall_k"],
        "sparse_weight": params["sparse_weight"],
        "rrf_k": params["rrf_k"],
        "reranker": RERANKER_MODEL if args.fusion == "function" else None,
        "rrf_rerank_enabled": settings.rag.rrf_rerank_enabled
        if args.fusion != "function"
        else None,
        "rrf_rerank_model": settings.rag.rrf_rerank_model
        if args.fusion != "function"
        else None,
        "questions_file": str(args.questions),
        "summary": {
            "metric": f"hit@{args.k}",
            "total": len(primary_results),
            "answerable": answerable_count,
            "refusal": len(bundle["refusal"]),
            "hit": primary_hits,
            "hit_rate": round(hit_rate, 4),
        },
        "results": primary_results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    for index, (_, hit_count) in enumerate(runs, start=1):
        rate = hit_count / answerable_count if answerable_count else 0.0
        print(
            f"run {index}/{args.repeat}: hit@{args.k}={hit_count}/{answerable_count} "
            f"({rate:.2%})"
        )
    print(
        f"wrote {args.output}: {len(primary_results)} results, "
        f"repeat={args.repeat}, stable={stable}"
    )
    if unstable:
        print(f"不稳定的题（{len(unstable)}）：")
        for item in unstable[:10]:
            print(f"  {item['id']}: hits={item['hits']} top_k_equal={item['top_k_equal']}")

    exit_code = 0
    if args.fusion == "function":
        mismatches = function_mismatches(
            primary_results,
            d1,
            args.k,
            strict=args.strict_d1,
        )
        if mismatches:
            exit_code = 1
            label = "top-5" if args.strict_d1 else "hit/hit_rank"
            print(f"function 模式 {label} 与 D1 不一致（{len(mismatches)} 题）：")
            for question_id, expected, actual in mismatches[:10]:
                print(f"  {question_id}: D1={expected} 本次={actual}")
        else:
            label = "top-5" if args.strict_d1 else "hit/hit_rank"
            print(f"function 模式逐题 {label} 与 D1 一致")
    else:
        baseline_hits = d1_hit_count(d1)
        worst_hit = min(hit_count for _, hit_count in runs)
        if worst_hit < baseline_hits:
            exit_code = 1
            print(f"{args.fusion} 命中低于 D1：最差一轮 {worst_hit} < D1 {baseline_hits}")
        elif d1:
            print(
                f"{args.fusion} 命中不低于 D1：最差一轮 {worst_hit} >= D1 {baseline_hits}"
            )

    if args.repeat > 1 and not stable:
        exit_code = 1
        print("重复运行结果不稳定")
    return exit_code


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--questions",
        type=Path,
        default=PROJECT_ROOT / "eval" / "questions.json",
    )
    parser.add_argument(
        "--output",
        "--out",
        dest="output",
        type=Path,
        default=PROJECT_ROOT / "eval" / "baseline.json",
    )
    parser.add_argument("--k", type=int, default=DEFAULT_K)
    parser.add_argument(
        "--fusion",
        choices=["function", "rrf", "dense"],
        default="function",
    )
    parser.add_argument("--recall-k", type=int, default=None)
    parser.add_argument("--recall-k-dense", type=int, default=None)
    parser.add_argument("--recall-k-sparse", type=int, default=None)
    parser.add_argument("--sparse-weight", type=float, default=None)
    parser.add_argument("--rrf-k", type=int, default=None)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--d1", type=Path, default=DEFAULT_D1)
    parser.add_argument(
        "--strict-d1",
        action="store_true",
        help="按逐题 top-k 父块严格比对 D1；默认只比对 hit/hit_rank",
    )
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat 必须 >= 1")
    return args


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
