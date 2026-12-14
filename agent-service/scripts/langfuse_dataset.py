"""从知识库生成检索评测题，并同步到 Langfuse Datasets 跑实验。

用法（在 agent-service 下）：
    .venv/bin/python -X utf8 scripts/langfuse_dataset.py generate
    .venv/bin/python -X utf8 scripts/langfuse_dataset.py sync --check
    .venv/bin/python -X utf8 scripts/langfuse_dataset.py sync
    .venv/bin/python -X utf8 scripts/langfuse_dataset.py run --run-name retrieval-baseline
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = PROJECT_ROOT / "eval"
DATASETS_DIR = PROJECT_ROOT / "datasets"
for path in (PROJECT_ROOT, EVAL_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

DEFAULT_DATASET = "wattsentry-retrieval-v1"
DEFAULT_SEED = DATASETS_DIR / "wattsentry_retrieval_v1.json"
DEFAULT_RESULT = DATASETS_DIR / "langfuse_last_run.json"
SCHEMA_VERSION = 1
MIN_CONTENT_CHARS = 20
MIN_QUESTION_CHARS = 8
MAX_QUESTION_CHARS = 80
MAX_LONGEST_COMMON_SUBSTRING = 12
NEAR_DUPLICATE_JACCARD = 0.9
SHINGLE_SIZE = 5
RETRIEVAL_K = 5
SCORE_NAMES = ("hit_at_1", "hit_at_3", "hit_at_5", "mrr", "doc_hit_at_5")

CONTEXT_PATTERNS = (
    "本文",
    "本段",
    "本章",
    "本节",
    "本手册",
    "上述",
    "上文",
    "前述",
    "该段",
    "该节",
    "这条",
    "此条",
    "前面提到",
    "如下所示",
)

SKIP_SECTION_PATTERNS = (
    "目录",
    "修订记录",
    "版本记录",
    "版本历史",
    "免责声明",
    "版权声明",
    "文档说明",
)

SKIP_CONTENT_PREFIXES = ("> 示例文档", "> 免责", "> 版权")

GENERATION_PROMPT = """你是储能运维知识库的评测出题人。

根据给定的文档片段生成一道中文问答题，要求：
1. 问题必须自包含，读者只看问题就能理解，不出现“本文”“该段”“上述”等指代。
2. 问题只能凭给定片段完整回答，不要引入片段外的知识。
3. 使用运维人员现场会问的自然表达，可以包含设备型号、告警码或系统名称作为锚点。
4. 不要照抄片段中连续 12 个以上汉字；问题应是提问，不是复述。
5. evidence 必须是片段中逐字出现的原文句子，用于证明问题可答。
6. difficulty 取 easy、medium、hard 之一。

只输出 JSON 字段 question、evidence、difficulty。"""


def content_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compact_text(text: str) -> str:
    return "".join(re.findall(r"[一-鿿A-Za-z0-9]", text))


def normalize_question(question: str) -> str:
    return compact_text(question).lower()


def longest_common_substring(left: str, right: str) -> int:
    left = compact_text(left)
    right = compact_text(right)
    if not left or not right:
        return 0
    previous = [0] * (len(right) + 1)
    best = 0
    for left_char in left:
        current = [0] * (len(right) + 1)
        for index, right_char in enumerate(right, start=1):
            if left_char == right_char:
                current[index] = previous[index - 1] + 1
                best = max(best, current[index])
        previous = current
    return best


def shingles(text: str, size: int = SHINGLE_SIZE) -> set[str]:
    compact = compact_text(text)
    if len(compact) < size:
        return {compact} if compact else set()
    return {compact[index : index + size] for index in range(len(compact) - size + 1)}


def shingle_jaccard(left: str, right: str) -> float:
    left_set = shingles(left)
    right_set = shingles(right)
    if not left_set or not right_set:
        return 0.0
    return len(left_set & right_set) / len(left_set | right_set)


def compute_kb_fingerprint(rows: list[Any]) -> str:
    entries = sorted(
        f"{row.doc_id}|{'/'.join(row.section_path or [])}|{content_sha256(row.content)}"
        for row in rows
    )
    return content_sha256("\n".join(entries))


def dataset_namespace(dataset_name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"wattsentry-dataset:{dataset_name}")


def stable_item_id(dataset_name: str, doc_id: int, section_path: list[str], sha: str) -> str:
    key = f"{doc_id}|{'/'.join(section_path)}|{sha}"
    return str(uuid.uuid5(dataset_namespace(dataset_name), key))


def is_eligible_chunk(content: str, section_path: list[str]) -> bool:
    stripped = (content or "").strip()
    if len(stripped) < MIN_CONTENT_CHARS:
        return False
    if stripped.startswith(SKIP_CONTENT_PREFIXES):
        return False
    section = " ".join(section_path or [])
    return not any(pattern in section for pattern in SKIP_SECTION_PATTERNS)


def question_issues(question: str, content: str, evidence: str) -> list[str]:
    issues: list[str] = []
    question = (question or "").strip()
    if not MIN_QUESTION_CHARS <= len(question) <= MAX_QUESTION_CHARS:
        issues.append(f"长度不在 {MIN_QUESTION_CHARS}-{MAX_QUESTION_CHARS}")
    if len(re.findall(r"[一-鿿]", question)) < 6:
        issues.append("中文内容过少")
    if any(pattern in question for pattern in CONTEXT_PATTERNS):
        issues.append("含上下文指代")
    if longest_common_substring(question, content) > MAX_LONGEST_COMMON_SUBSTRING:
        issues.append("与原文重合过长")
    if not (evidence or "").strip() or evidence.strip() not in content:
        issues.append("evidence 不是原文子串")
    return issues


def gold_parent_ids(parent: Any, rows: list[Any]) -> list[str]:
    gold = [str(parent.id)]
    for other in rows:
        if other.id == parent.id:
            continue
        if content_sha256(other.content) == content_sha256(parent.content):
            gold.append(str(other.id))
            continue
        shorter = min(len(parent.content), len(other.content))
        longer = max(len(parent.content), len(other.content))
        if longer and shorter / longer < 0.5:
            continue
        if shingle_jaccard(parent.content, other.content) >= NEAR_DUPLICATE_JACCARD:
            gold.append(str(other.id))
    return gold


def build_seed_item(
    parent: Any,
    rows: list[Any],
    dataset_name: str,
    question: str,
    evidence: str,
    difficulty: str,
    generator_model: str,
) -> dict[str, Any]:
    section_path = list(parent.section_path or [])
    sha = content_sha256(parent.content)
    gold_ids = gold_parent_ids(parent, rows)
    gold_docs = sorted(
        {row.doc_id for row in rows if str(row.id) in set(gold_ids)}
    )
    return {
        "id": stable_item_id(dataset_name, parent.doc_id, section_path, sha),
        "doc_id": parent.doc_id,
        "doc_name": parent.doc_name,
        "section_path": section_path,
        "content_sha256": sha,
        "parent_id": str(parent.id),
        "parent_ids": gold_ids,
        "doc_ids": gold_docs,
        "question": question.strip(),
        "evidence": evidence.strip(),
        "difficulty": difficulty,
        "generator_model": generator_model,
        "source": "kb_expansion",
        "schema_version": SCHEMA_VERSION,
    }


def validate_seed(seed: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key in ("schema_version", "dataset", "kb_fingerprint", "items"):
        if key not in seed:
            errors.append(f"缺少字段 {key}")
    if errors:
        return errors
    if seed["schema_version"] != SCHEMA_VERSION:
        errors.append(f"schema_version 应为 {SCHEMA_VERSION}")
    if not seed["dataset"]:
        errors.append("dataset 为空")
    items = seed["items"]
    if not isinstance(items, list) or not items:
        errors.append("items 为空")
        return errors
    seen_ids: set[str] = set()
    for index, item in enumerate(items):
        prefix = f"items[{index}]"
        for key in ("id", "question", "parent_ids", "doc_ids"):
            if not item.get(key):
                errors.append(f"{prefix} 缺少 {key}")
        if "section_path" not in item or not isinstance(item["section_path"], list):
            errors.append(f"{prefix} 缺少 section_path")
        if item.get("id") in seen_ids:
            errors.append(f"{prefix} item id 重复: {item.get('id')}")
        seen_ids.add(item.get("id"))
    return errors


def load_seed(path: Path) -> dict[str, Any]:
    seed = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_seed(seed)
    if errors:
        raise ValueError("种子文件校验失败：\n- " + "\n- ".join(errors))
    return seed


def seed_metadata(seed: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": seed["schema_version"],
        "collection": seed.get("collection"),
        "embedding_model": seed.get("embedding_model"),
        "parent_count": seed.get("parent_count"),
        "kb_fingerprint": seed["kb_fingerprint"],
        "generated_at": seed.get("generated_at"),
        "generator_model": seed.get("model"),
        "generation_prompt_sha256": seed.get("prompt_sha256"),
        "source": "kb_expansion",
    }


async def fetch_parent_chunks(doc_id: int | None = None) -> list[Any]:
    from sqlalchemy import select

    from app.infra.database import AsyncSessionFactory
    from app.rag.models import ParentChunk

    statement = select(ParentChunk)
    if doc_id:
        statement = statement.where(ParentChunk.doc_id == doc_id)
    async with AsyncSessionFactory() as session:
        rows = list((await session.scalars(statement)).all())
    return sorted(rows, key=lambda row: (row.doc_id, tuple(row.section_path or []), str(row.id)))


def build_generation_model() -> Any:
    from langchain.chat_models import init_chat_model
    from pydantic import BaseModel

    from app.core.config import settings

    class GeneratedQuestion(BaseModel):
        question: str
        evidence: str
        difficulty: str

    model = init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        timeout=120,
        max_retries=2,
        temperature=0,
        extra_body={"thinking": {"type": "disabled"}},
    )
    return model.with_structured_output(GeneratedQuestion), GeneratedQuestion


async def generate_one(
    model: Any,
    parent: Any,
    semaphore: asyncio.Semaphore,
) -> Any:
    section = " > ".join(parent.section_path or []) or "(无小节)"
    user_prompt = (
        f"文档：{parent.doc_name}\n"
        f"小节：{section}\n"
        f"片段：\n{parent.content}"
    )
    async with semaphore:
        last_error: Exception | None = None
        for _ in range(2):
            try:
                return await model.ainvoke(
                    [
                        {"role": "system", "content": GENERATION_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ]
                )
            except Exception as exc:  # noqa: BLE001 - 保留最后一次错误并明确失败
                last_error = exc
                await asyncio.sleep(1)
    raise RuntimeError(f"父块 {parent.id} 生成失败：{last_error}")


async def generate_seed(
    dataset_name: str,
    output: Path,
    limit: int | None,
    doc_id: int | None,
    concurrency: int,
) -> dict[str, Any]:
    from app.core.config import settings

    rows = await fetch_parent_chunks(doc_id=doc_id)
    all_rows = await fetch_parent_chunks()
    candidates = [row for row in rows if is_eligible_chunk(row.content, row.section_path or [])]
    if limit:
        candidates = candidates[:limit]
    if not candidates:
        raise RuntimeError("没有符合条件的父块，未生成题目")

    model, _ = build_generation_model()
    semaphore = asyncio.Semaphore(max(1, concurrency))
    results = await asyncio.gather(
        *(generate_one(model, parent, semaphore) for parent in candidates)
    )

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    rejected: list[tuple[str, list[str]]] = []
    duplicates = 0
    for parent, generated in zip(candidates, results, strict=True):
        question = getattr(generated, "question", "")
        evidence = getattr(generated, "evidence", "")
        difficulty = getattr(generated, "difficulty", "medium")
        issues = question_issues(question, parent.content, evidence)
        if difficulty not in {"easy", "medium", "hard"}:
            issues.append("difficulty 非法")
        normalized = normalize_question(question)
        if not issues and normalized in seen:
            issues.append("与已生成题目重复")

        if issues:
            generated = await generate_one(model, parent, semaphore)
            question = getattr(generated, "question", "")
            evidence = getattr(generated, "evidence", "")
            difficulty = getattr(generated, "difficulty", "medium")
            issues = question_issues(question, parent.content, evidence)
            if difficulty not in {"easy", "medium", "hard"}:
                issues.append("difficulty 非法")
            normalized = normalize_question(question)
            if not issues and normalized in seen:
                issues.append("与已生成题目重复")

        if issues:
            if "与已生成题目重复" in issues:
                duplicates += 1
            else:
                rejected.append((str(parent.id), issues))
            continue
        seen.add(normalized)
        items.append(
            build_seed_item(
                parent,
                all_rows,
                dataset_name,
                question,
                evidence,
                difficulty,
                settings.llm.chat_model,
            )
        )

    if not items:
        raise RuntimeError("没有题目通过校验，未写入种子文件")
    for parent_id, issues in rejected:
        print(f"[warn] 父块 {parent_id} 未通过校验：{', '.join(issues)}")

    seed = {
        "schema_version": SCHEMA_VERSION,
        "dataset": dataset_name,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": settings.llm.chat_model,
        "prompt_sha256": content_sha256(GENERATION_PROMPT),
        "collection": settings.rag.collection,
        "embedding_model": settings.rag.embedding_model,
        "parent_count": len(all_rows),
        "kb_fingerprint": compute_kb_fingerprint(all_rows),
        "items": items,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(seed, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"已生成 {len(items)} 题 / 候选 {len(candidates)} 个父块，"
        f"重复跳过 {duplicates} 题，校验未通过 {len(rejected)} 题，写入 {output}"
    )
    return seed


def require_langfuse_client() -> Any:
    from app.core import observability
    from app.core.config import settings

    if not settings.langfuse.tracing_enabled:
        print(
            "[preflight] Langfuse 未启用：请在 agent-service/.env 设置 "
            "LANGFUSE_TRACING_ENABLED=true",
            file=sys.stderr,
        )
        raise SystemExit(2)
    if not settings.langfuse.public_key or not settings.langfuse.secret_key:
        print(
            "[preflight] Langfuse 缺少 LANGFUSE_PUBLIC_KEY 或 LANGFUSE_SECRET_KEY",
            file=sys.stderr,
        )
        raise SystemExit(2)
    client = observability.get_langfuse()
    if client is None:
        print(
            "[preflight] Langfuse 客户端初始化失败，请检查密钥与 LANGFUSE_BASE_URL",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return client


def ensure_dataset(client: Any, name: str, metadata: dict[str, Any]) -> Any:
    from langfuse.api import NotFoundError

    try:
        return client.get_dataset(name)
    except NotFoundError:
        return client.create_dataset(
            name=name,
            description="WattSentry 检索评测集（由知识库父块扩充生成）",
            metadata=metadata,
        )


def sync_seed(
    client: Any,
    seed: dict[str, Any],
    *,
    check: bool,
    live_fingerprint: str,
    allow_kb_changed: bool,
) -> None:
    if seed["kb_fingerprint"] != live_fingerprint and not allow_kb_changed:
        raise ValueError(
            "知识库已变化：种子的 kb_fingerprint 与当前数据库不一致。"
            "请重新 generate，或显式传 --allow-kb-changed。"
        )
    dataset_name = seed["dataset"]
    if check:
        print(
            f"[check] dataset={dataset_name} items={len(seed['items'])} "
            f"parent_count={seed.get('parent_count')} fingerprint={seed['kb_fingerprint'][:12]}"
        )
        return

    ensure_dataset(client, dataset_name, seed_metadata(seed))
    errors: list[str] = []
    for index, item in enumerate(seed["items"], start=1):
        try:
            client.create_dataset_item(
                dataset_name=dataset_name,
                id=item["id"],
                input={"question": item["question"]},
                expected_output={
                    "doc_ids": item["doc_ids"],
                    "parent_ids": item["parent_ids"],
                },
                metadata={
                    "schema_version": item.get("schema_version", SCHEMA_VERSION),
                    "doc_id": item["doc_id"],
                    "doc_name": item["doc_name"],
                    "section_path": item["section_path"],
                    "content_sha256": item["content_sha256"],
                    "parent_id": item["parent_id"],
                    "difficulty": item["difficulty"],
                    "generator_model": item["generator_model"],
                    "source": item["source"],
                },
            )
        except Exception as exc:  # noqa: BLE001 - 汇总后统一失败
            errors.append(f"{item['id']}: {exc}")
        if index % 25 == 0 or index == len(seed["items"]):
            print(f"[sync] {index}/{len(seed['items'])}")
    if errors:
        raise RuntimeError("以下 item 同步失败：\n- " + "\n- ".join(errors))


def build_retriever() -> tuple[Any, Any]:
    from run_baseline import build_vector_store

    from app.rag.retriever import ParentChunkRetriever

    vector_store = build_vector_store()
    return ParentChunkRetriever(vector_store), vector_store


def build_task(
    retriever_factory: Any = build_retriever,
    *,
    fusion: str = "function",
    sparse_weight: float | None = None,
) -> Any:
    state: dict[str, Any] = {}

    async def task(*, item: Any, **_: Any) -> dict[str, Any]:
        if "retriever" not in state:
            state["retriever"], state["vector_store"] = retriever_factory()
        input_data = item.input if hasattr(item, "input") else item["input"]
        question = input_data["question"]
        started = time.perf_counter()
        if fusion == "function":
            chunks = await state["retriever"].retrieve(question, RETRIEVAL_K, 0, fusion="function")
        else:
            chunks = await state["retriever"].retrieve(
                question,
                RETRIEVAL_K,
                0,
                fusion="rrf",
                sparse_weight=0.0 if fusion == "dense" else sparse_weight,
            )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        parents = [
            {
                "parent_id": str(chunk.id),
                "doc_id": chunk.doc_id,
                "chars": len(chunk.content or ""),
            }
            for chunk in chunks
            if chunk is not None
        ]
        return {
            "parent_ids": [parent["parent_id"] for parent in parents],
            "doc_ids": [parent["doc_id"] for parent in parents],
            "top_k": parents,
            "elapsed_ms": elapsed_ms,
            "fallback": bool(getattr(chunks, "fallback", False)),
            "failed_channel": getattr(chunks, "failed_channel", None),
        }

    def close() -> None:
        vector_store = state.get("vector_store")
        if vector_store is not None:
            vector_store.client.close()

    setattr(task, "close", close)
    return task


def _evaluation(name: str, value: float, comment: str = "") -> Any:
    from langfuse import Evaluation

    return Evaluation(name=name, value=float(value), comment=comment)


def evaluate_retrieval(
    *,
    input: Any,
    output: Any,
    expected_output: Any,
    metadata: Any,
    **_: Any,
) -> list[Any]:
    gold = set((expected_output or {}).get("parent_ids") or [])
    expected_docs = set((expected_output or {}).get("doc_ids") or [])
    retrieved = list((output or {}).get("parent_ids") or [])
    ranks = {parent_id: rank for rank, parent_id in enumerate(retrieved, start=1)}
    hit_rank = next((ranks[parent_id] for parent_id in gold if parent_id in ranks), None)
    doc_hit = bool(expected_docs & set((output or {}).get("doc_ids") or []))
    return [
        _evaluation("hit_at_1", hit_rank is not None and hit_rank <= 1),
        _evaluation("hit_at_3", hit_rank is not None and hit_rank <= 3),
        _evaluation("hit_at_5", hit_rank is not None and hit_rank <= 5),
        _evaluation(
            "mrr",
            1 / hit_rank if hit_rank else 0.0,
            f"首个命中 rank={hit_rank}" if hit_rank else "top-5 未命中",
        ),
        _evaluation("doc_hit_at_5", doc_hit),
    ]


def evaluate_run(*, item_results: list[Any], **_: Any) -> list[Any]:
    values = {
        name: [
            evaluation.value
            for result in item_results
            for evaluation in result.evaluations
            if evaluation.name == name
        ]
        for name in ("hit_at_5", "mrr", "doc_hit_at_5")
    }
    count = max(1, len(item_results))
    return [
        _evaluation("hit_at_5_rate", sum(values["hit_at_5"]) / count, f"items={count}"),
        _evaluation("mean_mrr", sum(values["mrr"]) / count, f"items={count}"),
        _evaluation(
            "mean_doc_hit_at_5", sum(values["doc_hit_at_5"]) / count, f"items={count}"
        ),
    ]


def load_local_questions(path: Path) -> list[dict[str, Any]]:
    bundle = json.loads(path.read_text(encoding="utf-8"))
    data: list[dict[str, Any]] = []
    for question in bundle["questions"]:
        if question.get("type") != "answerable":
            continue
        data.append(
            {
                "input": {"question": question["question"]},
                "expected_output": {
                    "doc_ids": question.get("doc_ids", []),
                    "parent_ids": question.get("gold_parent_ids", []),
                },
                "metadata": {"id": question["id"], "type": question["type"]},
            }
        )
    if not data:
        raise ValueError(f"{path} 中没有可答题")
    return data


def default_run_name() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    try:
        import subprocess

        sha = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=PROJECT_ROOT,
            text=True,
        ).strip()
    except Exception:  # noqa: BLE001 - 无 git 时用时间戳
        sha = "nogit"
    return f"retrieval-{sha}-{stamp}"


def serialize_result(result: Any) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for item_result in result.item_results:
        item = item_result.item
        is_mapping = isinstance(item, dict)
        input_data = item["input"] if is_mapping else item.input
        item_id = (
            (item.get("metadata") or {}).get("id") if is_mapping else getattr(item, "id", None)
        )
        items.append(
            {
                "id": item_id,
                "question": (input_data or {}).get("question"),
                "output": item_result.output,
                "trace_id": item_result.trace_id,
                "evaluations": [
                    {
                        "name": evaluation.name,
                        "value": evaluation.value,
                        "comment": evaluation.comment,
                    }
                    for evaluation in item_result.evaluations
                ],
            }
        )
    return {
        "name": result.name,
        "run_name": result.run_name,
        "experiment_id": result.experiment_id,
        "experiment_url": result.experiment_url,
        "run_evaluations": [
            {
                "name": evaluation.name,
                "value": evaluation.value,
                "comment": evaluation.comment,
            }
            for evaluation in result.run_evaluations
        ],
        "items": items,
    }


def run_experiment(
    client: Any,
    seed: dict[str, Any],
    *,
    run_name: str,
    local_questions: Path | None,
    max_concurrency: int,
    output: Path,
    min_hit_rate: float | None,
    fusion: str = "function",
    sparse_weight: float | None = None,
) -> dict[str, Any]:
    task = build_task(fusion=fusion, sparse_weight=sparse_weight)
    experiment_metadata = {
        "fusion": fusion,
        "sparse_weight": "default" if sparse_weight is None else str(sparse_weight),
        "k": str(RETRIEVAL_K),
    }
    try:
        if local_questions is not None:
            data = load_local_questions(local_questions)
            expected_count = len(data)
            result = client.run_experiment(
                name="retrieval-local",
                run_name=run_name,
                data=data,
                task=task,
                evaluators=[evaluate_retrieval],
                run_evaluators=[evaluate_run],
                max_concurrency=max_concurrency,
                metadata=experiment_metadata,
            )
        else:
            dataset = client.get_dataset(seed["dataset"])
            expected_count = len(dataset.items)
            result = dataset.run_experiment(
                name="retrieval-dataset",
                run_name=run_name,
                task=task,
                evaluators=[evaluate_retrieval],
                run_evaluators=[evaluate_run],
                max_concurrency=max_concurrency,
                metadata=experiment_metadata,
            )
    finally:
        task.close()

    if len(result.item_results) != expected_count:
        raise RuntimeError(
            f"实验有 {expected_count - len(result.item_results)} 题失败被丢弃："
            f"expected={expected_count} actual={len(result.item_results)}"
        )
    for item_result in result.item_results:
        names = {evaluation.name for evaluation in item_result.evaluations}
        missing = set(SCORE_NAMES) - names
        if missing:
            raise RuntimeError(f"item {getattr(item_result.item, 'id', '?')} 缺少 score: {missing}")

    payload = serialize_result(result)
    if result.experiment_url is None:
        print("[warn] experiment_url 为空，无法在 UI 定位本次实验")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if min_hit_rate is not None:
        rates = [e.value for e in result.run_evaluations if e.name == "hit_at_5_rate"]
        if not rates or rates[0] < min_hit_rate:
            raise RuntimeError(f"hit@5={rates[0] if rates else 'n/a'} 低于阈值 {min_hit_rate}")
    print(
        f"实验 {result.run_name} 完成：{len(result.item_results)} 题，"
        f"hit@5={next((e.value for e in result.run_evaluations if e.name == 'hit_at_5_rate'), 'n/a')}"
    )
    if result.experiment_url:
        print(f"实验地址：{result.experiment_url}")
    print(f"本地结果：{output}（Langfuse UI 可能延迟 15-30 秒）")
    return payload


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="WattSentry Langfuse 检索数据集")
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="从知识库父块生成题目种子")
    generate.add_argument("--output", type=Path, default=DEFAULT_SEED)
    generate.add_argument("--limit", type=int, default=None)
    generate.add_argument("--doc-id", type=int, default=None)
    generate.add_argument("--concurrency", type=int, default=4)

    sync = subparsers.add_parser("sync", help="把种子同步到 Langfuse 数据集")
    sync.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    sync.add_argument("--check", action="store_true", help="只校验并打印，不写 Langfuse")
    sync.add_argument("--allow-kb-changed", action="store_true")

    run = subparsers.add_parser("run", help="跑检索实验")
    run.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    run.add_argument("--local-questions", type=Path, default=None)
    run.add_argument("--run-name", default=None)
    run.add_argument("--max-concurrency", type=int, default=1)
    run.add_argument("--output", type=Path, default=DEFAULT_RESULT)
    run.add_argument("--min-hit-rate", type=float, default=None)
    run.add_argument("--fusion", choices=("function", "rrf", "dense"), default="function")
    run.add_argument("--sparse-weight", type=float, default=None)

    return parser.parse_args(argv)


async def _live_fingerprint() -> str:
    try:
        return compute_kb_fingerprint(await fetch_parent_chunks())
    finally:
        from app.infra.database import close_database

        await close_database()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    client: Any | None = None
    try:
        if args.command == "generate":
            asyncio.run(
                generate_seed(
                    args.dataset,
                    args.output,
                    args.limit,
                    args.doc_id,
                    args.concurrency,
                )
            )
            return 0

        if args.command == "run" and args.local_questions is not None:
            seed: dict[str, Any] = {
                "dataset": args.dataset,
                "kb_fingerprint": "",
                "items": [],
            }
        else:
            seed = load_seed(args.seed)
            if seed["dataset"] != args.dataset:
                raise SystemExit(
                    f"种子属于 dataset {seed['dataset']}，与 --dataset {args.dataset} 不一致；"
                    "请重新 generate 或去掉 --dataset。"
                )

        if args.command == "sync":
            if not args.check:
                client = require_langfuse_client()
            live_fingerprint = asyncio.run(_live_fingerprint())
            sync_seed(
                client,
                seed,
                check=args.check,
                live_fingerprint=live_fingerprint,
                allow_kb_changed=args.allow_kb_changed,
            )
            return 0

        client = require_langfuse_client()
        if args.local_questions is None:
            live_fingerprint = asyncio.run(_live_fingerprint())
            if seed["kb_fingerprint"] != live_fingerprint:
                raise SystemExit(
                    "知识库已变化：种子指纹与当前数据库不一致，请重新 generate。"
                )
        run_experiment(
            client,
            seed,
            run_name=args.run_name or default_run_name(),
            local_questions=args.local_questions,
            max_concurrency=args.max_concurrency,
            output=args.output,
            min_hit_rate=args.min_hit_rate,
            fusion=args.fusion,
            sparse_weight=args.sparse_weight,
        )
        return 0
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - CLI 统一失败出口
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    finally:
        if client is not None:
            from app.core.observability import shutdown_langfuse

            shutdown_langfuse()


if __name__ == "__main__":
    raise SystemExit(main())
