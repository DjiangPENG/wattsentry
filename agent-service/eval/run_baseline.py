"""只跑检索层的评测基线：读取 questions.json，输出 top-k 父块与 hit@k。"""

import argparse
import asyncio
import json
import sys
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


def resolved_params(args: argparse.Namespace) -> dict:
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

    sparse_weight = args.sparse_weight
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
) -> tuple[list[dict], bool, str | None]:
    chunks = await retriever.retrieve(
        question,
        args.k,
        0,
        fusion=args.fusion,
        recall_k=args.recall_k,
        recall_k_dense=args.recall_k_dense,
        recall_k_sparse=args.recall_k_sparse,
        sparse_weight=args.sparse_weight,
        rrf_k=args.rrf_k,
    )

    parents: list[dict] = []
    for chunk in chunks:
        if chunk is None:
            continue
        item = {
            "parent_id": str(chunk.id),
            "doc_id": chunk.doc_id,
        }
        channels = getattr(chunk, "rrf_channels", None)
        if channels:
            item["rrf_channels"] = channels
        parents.append(item)

    fallback = bool(getattr(chunks, "fallback", False))
    failed_channel = getattr(chunks, "failed_channel", None)
    return parents, fallback, failed_channel


def function_mismatches(
    results: list[dict],
    d1: dict[str, dict],
    k: int,
) -> list[tuple[str, list[str], list[str]]]:
    mismatches: list[tuple[str, list[str], list[str]]] = []
    for item in results:
        expected = [
            parent.get("parent_id")
            for parent in d1.get(item["id"], {}).get("top_k", [])
        ][:k]
        actual = [parent.get("parent_id") for parent in item["top_k"]][:k]
        if expected != actual:
            mismatches.append((item["id"], expected, actual))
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
    params = resolved_params(args)
    vector_store = build_vector_store()
    retriever = ParentChunkRetriever(vector_store)
    results: list[dict] = []
    hit_count = 0
    try:
        for index, question in enumerate(bundle["questions"], start=1):
            parents, fallback, failed_channel = await retrieve_parents(
                retriever,
                question["question"],
                args,
            )
            entry = {
                "id": question["id"],
                "type": question["type"],
                "question": question["question"],
                "doc_ids": question.get("doc_ids", []),
                "top_k": parents,
                "fallback": fallback,
                "failed_channel": failed_channel,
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
                f"[{index}/{len(bundle['questions'])}] {question['id']} "
                f"parents={len(parents)} hit={entry['hit']}"
                + (" fallback=" + str(failed_channel) if fallback else "")
            )
    finally:
        vector_store.client.close()

    answerable_count = len(bundle["answerable"])
    hit_rate = hit_count / answerable_count if answerable_count else 0.0
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "collection": settings.rag.collection,
        "fusion": args.fusion,
        "k": args.k,
        "recall_k": params["recall_k"],
        "sparse_weight": params["sparse_weight"],
        "rrf_k": params["rrf_k"],
        "reranker": RERANKER_MODEL if args.fusion == "function" else None,
        "rrf_rerank_enabled": settings.rag.rrf_rerank_enabled
        if args.fusion == "rrf"
        else None,
        "rrf_rerank_model": settings.rag.rrf_rerank_model
        if args.fusion == "rrf"
        else None,
        "questions_file": str(args.questions),
        "summary": {
            "metric": f"hit@{args.k}",
            "total": len(results),
            "answerable": answerable_count,
            "refusal": len(bundle["refusal"]),
            "hit": hit_count,
            "hit_rate": round(hit_rate, 4),
        },
        "results": results,
    }
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"wrote {args.output}: {len(results)} results, "
        f"{payload['summary']['metric']}={hit_count}/{answerable_count} "
        f"({hit_rate:.2%})"
    )

    exit_code = 0
    if args.fusion == "function":
        mismatches = function_mismatches(results, d1, args.k)
        if mismatches:
            exit_code = 1
            print(f"function 模式与 D1 不一致（{len(mismatches)} 题）：")
            for question_id, expected, actual in mismatches[:10]:
                print(f"  {question_id}: D1={expected} 本次={actual}")
        else:
            print("function 模式逐题与 D1 一致")
    else:
        baseline_hits = d1_hit_count(d1)
        if hit_count < baseline_hits:
            exit_code = 1
            print(f"rrf 命中低于 D1：本次 {hit_count} < D1 {baseline_hits}")
        elif d1:
            print(f"rrf 命中不低于 D1：本次 {hit_count} >= D1 {baseline_hits}")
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
        type=Path,
        default=PROJECT_ROOT / "eval" / "baseline.json",
    )
    parser.add_argument("--k", type=int, default=DEFAULT_K)
    parser.add_argument(
        "--fusion",
        choices=["function", "rrf"],
        default="function",
    )
    parser.add_argument("--recall-k", type=int, default=None)
    parser.add_argument("--recall-k-dense", type=int, default=None)
    parser.add_argument("--recall-k-sparse", type=int, default=None)
    parser.add_argument("--sparse-weight", type=float, default=None)
    parser.add_argument("--rrf-k", type=int, default=None)
    parser.add_argument("--d1", type=Path, default=DEFAULT_D1)
    parser.add_argument("--validate-only", action="store_true")
    return parser.parse_args()


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
