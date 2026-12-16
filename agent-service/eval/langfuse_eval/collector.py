from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import httpx

from eval.http_collect import collect_answer, create_thread, login
from eval.langfuse_eval.constants import DEFAULT_SEED
from eval.langfuse_eval.items import (
    extract_dataset_item_id,
    extract_item_type,
    extract_question,
)


class CollectError(RuntimeError):
    """采集前置条件不满足。"""


def load_seed_evidence(seed_path: Path = DEFAULT_SEED) -> dict[str, str]:
    """读取本地 seed，返回 item id -> evidence 映射；文件缺失时返回空映射。"""
    path = Path(seed_path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    evidence: dict[str, str] = {}
    for item in data.get("items") or []:
        item_id = str(item.get("id") or "")
        text = str(item.get("evidence") or "").strip()
        if item_id and text:
            evidence[item_id] = text
    return evidence


def _sorted_refs(refs: dict[str, Any]) -> list[dict[str, Any]]:
    items = [item for item in refs.values() if isinstance(item, dict)]
    indexed = list(enumerate(items, start=1))

    def sort_key(pair: tuple[int, dict[str, Any]]) -> tuple[int, float]:
        index, ref = pair
        number = ref.get("number")
        if isinstance(number, (int, float)) and not isinstance(number, bool):
            return (0, float(number))
        return (1, float(index))

    return [ref for _, ref in sorted(indexed, key=sort_key)]


def collect_row(
    item: Any,
    *,
    http_client: Any,
    headers: dict[str, str],
    timeout: Any,
    evidence_map: dict[str, str],
) -> dict[str, Any]:
    """采集单个数据集 item；所有失败都落为明确状态，不伪造内容。"""
    item_id = extract_dataset_item_id(item)
    question = extract_question(item)
    row: dict[str, Any] = {
        "id": item_id,
        "question": question,
        "answer": "",
        "contexts": [],
        "refs": [],
        "reference": evidence_map.get(item_id, ""),
        "type": extract_item_type(item),
        "status": "error",
        "error": None,
    }
    if not question:
        row["error"] = "题目为空"
        return row

    try:
        thread_id = create_thread(
            http_client, headers, f"eval {item_id or question[:24]}"
        )
        result = collect_answer(http_client, headers, thread_id, question, timeout)
    except Exception as exc:  # noqa: BLE001 - 采集失败按行记录
        row["error"] = str(exc)
        return row

    answer = str(result.get("answer") or "").strip()
    refs = _sorted_refs(result.get("refs") or {})
    contexts = [
        str(ref["content"])
        for ref in refs
        if isinstance(ref.get("content"), str) and ref["content"].strip()
    ]
    errors = [str(error) for error in (result.get("errors") or [])]
    row.update({"answer": answer, "contexts": contexts, "refs": refs})
    if errors:
        row["status"] = "error"
        row["error"] = "；".join(errors)
    elif not answer:
        row["status"] = "error"
        row["error"] = "回答为空"
    elif not contexts:
        row["status"] = "no_context"
        row["error"] = "无检索上下文"
    else:
        row["status"] = "ok"
        row["error"] = None
    return row


def collect_dataset(
    client: Any,
    *,
    dataset_name: str,
    seed_path: Path,
    collected_file: Path,
    http_client: Any,
    headers: dict[str, str],
    timeout: Any,
    limit: int | None = None,
    on_row: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    dataset = client.get_dataset(dataset_name)
    items = list(dataset.items)
    if limit is not None:
        items = items[: max(0, limit)]
    evidence_map = load_seed_evidence(seed_path)
    rows: list[dict[str, Any]] = []
    output = Path(collected_file)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for item in items:
            row = collect_row(
                item,
                http_client=http_client,
                headers=headers,
                timeout=timeout,
                evidence_map=evidence_map,
            )
            rows.append(row)
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            if on_row is not None:
                on_row(row)
    return rows


def run_collect(
    client: Any,
    *,
    dataset_name: str,
    seed_path: Path,
    collected_file: Path,
    base_url: str,
    username: str | None,
    password: str | None,
    timeout: float,
    limit: int | None = None,
    http_client_factory: Callable[[], Any] | None = None,
    on_row: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    if not username or not password:
        raise CollectError("采集需要 --username 与 --password（或 WATTSENTRY_PASSWORD）")

    def default_factory() -> Any:
        return httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout, connect=10.0),
            follow_redirects=True,
        )

    factory = http_client_factory or default_factory
    http_client = factory()
    try:
        headers = login(http_client, username, password)
        return collect_dataset(
            client,
            dataset_name=dataset_name,
            seed_path=seed_path,
            collected_file=collected_file,
            http_client=http_client,
            headers=headers,
            timeout=httpx.Timeout(timeout, connect=10.0),
            limit=limit,
            on_row=on_row,
        )
    finally:
        close = getattr(http_client, "close", None)
        if callable(close):
            close()
