"""只跑检索层的评测基线：读取 questions.json，输出 top-k 父块与 hit@k。"""

import argparse
import asyncio
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from langchain_milvus import BM25BuiltInFunction, Milvus

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from app.core.config import settings  # noqa: E402
from app.rag.embeddings import build_embeddings  # noqa: E402
from app.rag.query_concepts import split_query_concepts  # noqa: E402
from app.rag.retriever import ParentChunkRetriever  # noqa: E402
from report import classify_refusal, e2e_metrics  # noqa: E402

DEFAULT_K = 5
DEFAULT_D1 = PROJECT_ROOT / "eval" / "baseline.json"
DEFAULT_CONCEPT_OUTPUT = PROJECT_ROOT / "eval" / "multi_concept_last_run.json"
DEFAULT_E2E_OUTPUT = PROJECT_ROOT.parent / "reports" / "u1_e2e.json"
RERANKER_MODEL = "gte-rerank-v2"
RETRIEVAL_RETRY_DELAYS = (0.0, 2.0, 5.0)

MULTI_CONCEPT_CASES = [
    {
        "id": "mc001",
        "question": (
            "PCS-2500 报 E-021 过温降额的常见原因有哪些；"
            "现场应按什么顺序排查；恢复功率需要满足什么条件"
        ),
        "concepts": [
            {
                "gold_parent_ids": ["9912d9b0-4a6b-4a04-a29d-a70536c56910"],
                "doc_ids": [102],
            },
            {
                "gold_parent_ids": ["5af5f0b8-d864-4917-a058-ea8f1bae17e4"],
                "doc_ids": [105],
            },
            {
                "gold_parent_ids": ["0e6aaf7f-6519-477f-a1d2-ed619028ecf4"],
                "doc_ids": [105],
            },
        ],
    },
    {
        "id": "mc002",
        "question": (
            "热失控早期预警的温度和气体判据是什么；"
            "消防系统季度检查需要检查哪些部件并核对什么信号；"
            "可燃气体探测器的月度检查要求是什么"
        ),
        "concepts": [
            {
                "gold_parent_ids": ["f56b37b6-a9ee-4f9b-bb1c-a89cadf4ba87"],
                "doc_ids": [107],
            },
            {
                "gold_parent_ids": ["9e56f4f6-56a2-4741-9f1f-905b1a43bcdf"],
                "doc_ids": [110],
            },
            {
                "gold_parent_ids": ["7a350851-fd74-4110-820e-3ae71657f68d"],
                "doc_ids": [110],
            },
        ],
    },
    {
        "id": "mc003",
        "question": (
            "电池簇月度巡检的压差检查要求是什么；"
            "B-201 簇间压差的静态和动态阈值分别是多少"
        ),
        "concepts": [
            {
                "gold_parent_ids": ["8ad30e4e-e54c-450c-96a1-5f47a82e4326"],
                "doc_ids": [108],
            },
            {
                "gold_parent_ids": ["f5c60dd8-5426-4d04-91b1-862fea394f10"],
                "doc_ids": [104],
            },
        ],
    },
    {
        "id": "mc004",
        "question": (
            "并网点功率因数低于 0.95 被考核时应如何排查；"
            "EMS 对功率因数通常控制在什么范围"
        ),
        "concepts": [
            {
                "gold_parent_ids": ["630f08f7-3b8d-4d29-aa4f-623d8fd5d2a3"],
                "doc_ids": [106],
            },
            {
                "gold_parent_ids": ["3c683636-b81d-4de7-82c4-b9434afe7068"],
                "doc_ids": [103],
            },
        ],
    },
]


def percentile(values: list[int], ratio: float) -> int | None:
    """最近秩法；例如 10 个值的 P90 取第 9 个。"""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, math.ceil(ratio * len(ordered)) - 1)
    return ordered[min(rank, len(ordered) - 1)]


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


def _decode_sse_data(raw: str):
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def collect_sse(lines) -> dict:
    """把 SSE 行流整理成 answer / refs / usage / errors。"""
    answer_parts: list[str] = []
    refs: dict[str, dict] = {}
    usage: dict | None = None
    errors: list[str] = []
    event_name: str | None = None
    data_lines: list[str] = []

    def handle() -> bool:
        nonlocal usage
        payload = _decode_sse_data("\n".join(data_lines)) if data_lines else None
        if event_name == "message" and payload is not None:
            answer_parts.append(payload if isinstance(payload, str) else str(payload))
        elif event_name == "additional_info" and isinstance(payload, dict):
            for ref_id, item in payload.items():
                if isinstance(item, dict):
                    refs[str(ref_id)] = {
                        **item,
                        "refId": item.get("refId", str(ref_id)),
                    }
        elif event_name == "usage" and isinstance(payload, dict):
            usage = payload
        elif event_name == "error":
            errors.append(str(payload))
        return event_name == "done"

    for raw_line in lines:
        line = raw_line.rstrip("\r")
        if line == "":
            if event_name is not None or data_lines:
                if handle():
                    break
            event_name = None
            data_lines = []
            continue
        if line.startswith("event:"):
            event_name = line[len("event:"):].strip()
        elif line.startswith("data:"):
            value = line[len("data:"):]
            if value.startswith(" "):
                value = value[1:]
            data_lines.append(value)
    else:
        if event_name is not None or data_lines:
            handle()

    return {
        "answer": "".join(answer_parts),
        "refs": refs,
        "usage": usage,
        "errors": errors,
    }


def login(client, username: str, password: str) -> dict[str, str]:
    csrf_response = client.get("/api/v1/auth/csrf")
    if csrf_response.status_code != 200:
        raise RuntimeError(f"CSRF 获取失败：HTTP {csrf_response.status_code}")
    try:
        csrf_token = csrf_response.json().get("csrf_token")
    except (ValueError, AttributeError):
        csrf_token = None
    csrf_token = csrf_token or client.cookies.get("wattsentry_csrf")
    if not csrf_token:
        raise RuntimeError("CSRF Token 缺失")

    headers = {"X-CSRF-Token": csrf_token}
    response = client.post(
        "/api/v1/auth/login",
        headers=headers,
        json={"username": username, "password": password},
    )
    if response.status_code != 200:
        detail = getattr(response, "text", "")[:200]
        raise RuntimeError(f"登录失败：HTTP {response.status_code} {detail}".strip())

    refreshed = getattr(response, "cookies", None)
    token = (
        refreshed.get("wattsentry_csrf") if refreshed is not None else None
    ) or client.cookies.get("wattsentry_csrf") or csrf_token
    return {"X-CSRF-Token": token}


def create_thread(client, headers: dict[str, str], title: str) -> str:
    response = client.post(
        "/api/v1/chat-threads",
        headers=headers,
        json={"title": title},
    )
    if response.status_code != 200:
        raise RuntimeError(f"创建会话失败：HTTP {response.status_code}")
    thread_id = response.json().get("id")
    if not thread_id:
        raise RuntimeError("创建会话响应缺少 id")
    return str(thread_id)


def collect_answer(
    client,
    headers: dict[str, str],
    thread_id: str,
    message: str,
    timeout,
) -> dict:
    with client.stream(
        "POST",
        "/api/v1/chat",
        headers=headers,
        json={"thread_id": thread_id, "message": message},
        timeout=timeout,
    ) as response:
        if response.status_code != 200:
            return {
                "answer": "",
                "refs": {},
                "usage": None,
                "errors": [f"HTTP {response.status_code}"],
            }
        return collect_sse(response.iter_lines())


def build_e2e_payload(
    entries: list[dict],
    base_url: str,
    generated_at: str | None = None,
) -> dict:
    return {
        "generated_at": generated_at
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "e2e",
        "base_url": base_url,
        "counts": {
            "total": len(entries),
            "answerable": sum(
                1 for item in entries if item.get("type") == "answerable"
            ),
            "refusal": sum(
                1 for item in entries if item.get("type") == "refusal"
            ),
            "errors": sum(1 for item in entries if item.get("error")),
        },
        "summary": e2e_metrics({"results": entries}),
        "results": entries,
    }


async def run_e2e(args: argparse.Namespace) -> int:
    password = args.password or os.getenv("WATTSENTRY_PASSWORD")
    if not args.username or not password:
        print(
            "e2e 需要 --username 与 --password"
            "（或通过 WATTSENTRY_PASSWORD 环境变量提供密码）"
        )
        return 2

    bundle = load_questions(args.questions)
    timeout = httpx.Timeout(args.e2e_timeout, connect=10.0)
    entries: list[dict] = []

    with httpx.Client(
        base_url=args.base_url.rstrip("/"),
        timeout=timeout,
        follow_redirects=True,
    ) as client:
        try:
            headers = login(client, args.username, password)
        except Exception as exc:
            print(f"登录失败：{exc}")
            return 1

        for index, question in enumerate(bundle["questions"], start=1):
            started = time.perf_counter()
            error = None
            result = {"answer": "", "refs": {}, "usage": None, "errors": []}
            try:
                thread_id = create_thread(
                    client,
                    headers,
                    f"eval {question['id']}",
                )
                result = collect_answer(
                    client,
                    headers,
                    thread_id,
                    question["question"],
                    timeout,
                )
                if result["errors"]:
                    error = "；".join(result["errors"])
            except Exception as exc:
                error = str(exc)

            elapsed_ms = int((time.perf_counter() - started) * 1000)
            answer = result["answer"]
            refs = sorted(
                result["refs"].values(),
                key=lambda item: item.get("number", 0),
            )
            entry = {
                "id": question["id"],
                "type": question["type"],
                "question": question["question"],
                "answer": answer,
                "refs": refs,
                "refusal": (
                    classify_refusal(question["type"], answer)
                    if not error
                    else None
                ),
                "usage": result["usage"],
                "elapsed_ms": elapsed_ms,
                "error": error,
            }
            entries.append(entry)
            print(
                f"[{index}/{len(bundle['questions'])}] {question['id']} "
                f"chars={len(answer)} refusal={entry['refusal']}"
                + (f" error={error}" if error else "")
            )

    payload = build_e2e_payload(entries, args.base_url)
    args.e2e_output.parent.mkdir(parents=True, exist_ok=True)
    args.e2e_output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"wrote {args.e2e_output}: {len(entries)} results, "
        f"errors={payload['counts']['errors']}"
    )
    return 0 if payload["counts"]["errors"] == 0 else 1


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


def parents_from_chunks(chunks) -> list[dict]:
    parents: list[dict] = []
    for chunk in chunks:
        if chunk is None:
            continue
        score = getattr(chunk, "rrf_score", None)
        if score is None:
            score = getattr(chunk, "score", None)
        item = {
            "parent_id": str(chunk.id),
            "doc_id": chunk.doc_id,
            "score": float(score) if score is not None else None,
            "chars": len(chunk.content or ""),
        }
        channels = getattr(chunk, "rrf_channels", None)
        if channels:
            item["rrf_channels"] = channels
        parents.append(item)
    return parents


def _is_transient_retrieval_error(exc: BaseException) -> bool:
    message = str(exc)
    return "context deadline exceeded" in message or "code=10001" in message


async def retrieve_parents(
    retriever: ParentChunkRetriever,
    question: str,
    args: argparse.Namespace,
    retrieval_fusion: str,
    sparse_weight: float | None,
    *,
    multi_concept: bool = False,
) -> tuple[list[dict], bool, str | None]:
    retrieve = (
        retriever.retrieve_multi_concept
        if multi_concept
        else retriever.retrieve
    )
    chunks = None
    for attempt, delay in enumerate(RETRIEVAL_RETRY_DELAYS, start=1):
        if delay:
            await asyncio.sleep(delay)
        try:
            chunks = await retrieve(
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
            break
        except Exception as exc:
            if (
                not _is_transient_retrieval_error(exc)
                or attempt == len(RETRIEVAL_RETRY_DELAYS)
            ):
                raise
            print(
                f"检索瞬时失败，重试 {attempt}/{len(RETRIEVAL_RETRY_DELAYS)}: "
                f"{str(exc)[:120]}"
            )
    if chunks is None:
        raise RuntimeError("检索失败且没有可返回的结果")

    parents = parents_from_chunks(chunks)
    fallback = bool(getattr(chunks, "fallback", False))
    failed_channel = getattr(chunks, "failed_channel", None)
    return parents, fallback, failed_channel


def concept_coverage(
    concepts: list[dict],
    parents: list[dict],
) -> list[dict]:
    retrieved = {parent["parent_id"] for parent in parents}
    coverage: list[dict] = []
    for index, concept in enumerate(concepts, start=1):
        gold = set(concept["gold_parent_ids"])
        coverage.append(
            {
                "index": index,
                "doc_ids": concept.get("doc_ids", []),
                "gold_parent_ids": sorted(gold),
                "covered": bool(gold & retrieved),
            }
        )
    return coverage


async def evaluate_concept_cases(
    retriever: ParentChunkRetriever,
    args: argparse.Namespace,
    retrieval_fusion: str,
    sparse_weight: float | None,
) -> tuple[list[dict], dict, int]:
    cases: list[dict] = []
    single_elapsed: list[int] = []
    multi_elapsed: list[int] = []
    multi_all_covered = True
    single_missed = 0

    for run_label in range(1, args.repeat + 1):
        for case in MULTI_CONCEPT_CASES:
            fragments = split_query_concepts(case["question"])
            if len(fragments) != len(case["concepts"]):
                raise SystemExit(
                    f"{case['id']} 拆分数量 {len(fragments)} 与概念数 "
                    f"{len(case['concepts'])} 不一致"
                )

            started = time.perf_counter()
            single_parents, single_fallback, single_failed = (
                await retrieve_parents(
                    retriever,
                    case["question"],
                    args,
                    retrieval_fusion,
                    sparse_weight,
                    multi_concept=False,
                )
            )
            single_ms = int((time.perf_counter() - started) * 1000)

            started = time.perf_counter()
            multi_parents, multi_fallback, multi_failed = await retrieve_parents(
                retriever,
                case["question"],
                args,
                retrieval_fusion,
                sparse_weight,
                multi_concept=True,
            )
            multi_ms = int((time.perf_counter() - started) * 1000)

            single_coverage = concept_coverage(case["concepts"], single_parents)
            multi_coverage = concept_coverage(case["concepts"], multi_parents)
            single_missing = [
                item["index"] for item in single_coverage if not item["covered"]
            ]
            multi_missing = [
                item["index"] for item in multi_coverage if not item["covered"]
            ]

            single_missed += int(bool(single_missing))
            if multi_missing:
                multi_all_covered = False
            single_elapsed.append(single_ms)
            multi_elapsed.append(multi_ms)

            cases.append(
                {
                    "id": case["id"],
                    "run": run_label,
                    "question": case["question"],
                    "concepts": [
                        {**concept, "query": fragment}
                        for concept, fragment in zip(
                            case["concepts"], fragments
                        )
                    ],
                    "single": {
                        "top_k": single_parents,
                        "coverage": single_coverage,
                        "missing": single_missing,
                        "fallback": single_fallback,
                        "failed_channel": single_failed,
                        "elapsed_ms": single_ms,
                    },
                    "multi": {
                        "top_k": multi_parents,
                        "coverage": multi_coverage,
                        "missing": multi_missing,
                        "fallback": multi_fallback,
                        "failed_channel": multi_failed,
                        "elapsed_ms": multi_ms,
                    },
                }
            )
            print(
                f"[{case['id']} run {run_label}/{args.repeat}] "
                f"single_missing={single_missing} "
                f"multi_missing={multi_missing} "
                f"single_ms={single_ms} multi_ms={multi_ms}"
            )

    summary = {
        "cases": len(MULTI_CONCEPT_CASES),
        "runs": args.repeat,
        "multi_all_covered": multi_all_covered,
        "single_missed_cases": single_missed,
        "p90_ms": {
            "single": percentile(single_elapsed, 0.9),
            "multi": percentile(multi_elapsed, 0.9),
        },
    }
    exit_code = 0 if multi_all_covered and single_missed > 0 else 1
    return cases, summary, exit_code


async def run_concept_eval(args: argparse.Namespace) -> int:
    retrieval_fusion, sparse_weight = resolve_fusion(args)
    vector_store = build_vector_store()
    retriever = ParentChunkRetriever(vector_store)
    try:
        cases, summary, exit_code = await evaluate_concept_cases(
            retriever,
            args,
            retrieval_fusion,
            sparse_weight,
        )
    finally:
        vector_store.client.close()

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "concept_eval",
        "collection": settings.rag.collection,
        "fusion": args.fusion,
        "retrieval_fusion": retrieval_fusion,
        "k": args.k,
        "repeat": args.repeat,
        "summary": summary,
        "cases": cases,
    }
    args.concept_output.parent.mkdir(parents=True, exist_ok=True)
    args.concept_output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"multi_all_covered={summary['multi_all_covered']} "
        f"single_missed_cases={summary['single_missed_cases']} "
        f"p90_ms.single={summary['p90_ms']['single']} "
        f"p90_ms.multi={summary['p90_ms']['multi']}"
    )
    print(f"wrote {args.concept_output}")
    return exit_code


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
    if args.dump_answers:
        return await run_e2e(args)
    if args.concept_eval:
        return await run_concept_eval(args)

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
            "p90_ms": percentile(
                [item["elapsed_ms"] for item in primary_results],
                0.9,
            ),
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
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
    parser.add_argument(
        "--concept-eval",
        action="store_true",
        help="运行 4 道多概念验收题，记录概念覆盖与 P90",
    )
    parser.add_argument(
        "--concept-output",
        type=Path,
        default=DEFAULT_CONCEPT_OUTPUT,
    )
    parser.add_argument(
        "--dump-answers",
        action="store_true",
        help="走真实 HTTP 登录与 SSE 对话，另存端到端答案到 --e2e-output",
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8300",
        help="后端地址，默认 http://127.0.0.1:8300",
    )
    parser.add_argument("--username", help="登录用户名")
    parser.add_argument(
        "--password",
        help="登录密码；未提供时读取 WATTSENTRY_PASSWORD 环境变量",
    )
    parser.add_argument(
        "--e2e-output",
        type=Path,
        default=DEFAULT_E2E_OUTPUT,
    )
    parser.add_argument(
        "--e2e-timeout",
        type=float,
        default=300.0,
        help="单题 SSE 读取超时（秒），默认 300",
    )
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat 必须 >= 1")
    if args.e2e_timeout <= 0:
        parser.error("--e2e-timeout 必须 > 0")
    return args


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
