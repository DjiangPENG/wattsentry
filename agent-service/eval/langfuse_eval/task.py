from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from eval.langfuse_eval.items import (
    _get,
    extract_dataset_item_id,
    extract_input,
    extract_item_type,
    extract_question,
)


class CollectedFileError(RuntimeError):
    """采集文件缺失、为空或不含有效样本。"""


def load_collected_rows(path: Path) -> list[dict[str, Any]]:
    file_path = Path(path)
    if not file_path.exists():
        raise CollectedFileError(
            f"采集文件不存在：{file_path}；请先运行 --mode collect"
        )
    rows: list[dict[str, Any]] = []
    for line_no, raw in enumerate(
        file_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CollectedFileError(
                f"采集文件第 {line_no} 行不是合法 JSON：{exc}"
            ) from exc
        if not isinstance(row, dict):
            raise CollectedFileError(f"采集文件第 {line_no} 行不是 JSON 对象")
        rows.append(row)
    if not rows:
        raise CollectedFileError(f"采集文件为空：{file_path}；请先运行 --mode collect")
    if not any(is_scorable_row(row) for row in rows):
        raise CollectedFileError(
            f"采集文件不含有效样本：{file_path}；请先重新运行 --mode collect"
        )
    return rows


def is_scorable_row(row: dict[str, Any]) -> bool:
    if row.get("status") != "ok":
        return False
    if not str(row.get("answer") or "").strip():
        return False
    contexts = row.get("contexts") or []
    return isinstance(contexts, list) and any(
        isinstance(context, str) and context.strip() for context in contexts
    )


def is_scorable_output(output: Any) -> bool:
    if not isinstance(output, dict):
        return False
    if output.get("status") != "ok":
        return False
    if not str(output.get("answer") or "").strip():
        return False
    contexts = output.get("contexts") or []
    return isinstance(contexts, list) and any(
        isinstance(context, str) and context.strip() for context in contexts
    )


def build_lookup(
    rows: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_question: dict[str, dict[str, Any]] = {}
    for row in rows:
        row_id = str(row.get("id") or "")
        if row_id:
            by_id[row_id] = row
        question = str(row.get("question") or "").strip()
        if question and question not in by_question:
            by_question[question] = row
    return by_id, by_question


def _matching_keys(item: Any) -> tuple[list[str], str]:
    id_keys: list[str] = []
    direct_id = _get(item, "id")
    if direct_id:
        id_keys.append(str(direct_id))
    metadata = _get(item, "metadata")
    if isinstance(metadata, dict) and metadata.get("id"):
        id_keys.append(str(metadata["id"]))
    input_data = extract_input(item)
    if isinstance(input_data, dict) and input_data.get("id"):
        id_keys.append(str(input_data["id"]))
    return id_keys, extract_question(item)


def find_row(
    item: Any,
    by_id: dict[str, dict[str, Any]],
    by_question: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    id_keys, question = _matching_keys(item)
    for key in id_keys:
        if key in by_id:
            return by_id[key]
    if question and question in by_question:
        return by_question[question]
    return None


def build_task(rows: list[dict[str, Any]]):
    by_id, by_question = build_lookup(rows)

    async def task(*, item: Any, **_: Any) -> dict[str, Any]:
        question = extract_question(item)
        row = find_row(item, by_id, by_question)
        if row is None:
            return {
                "id": extract_dataset_item_id(item),
                "question": question,
                "answer": "",
                "contexts": [],
                "refs": [],
                "reference": "",
                "type": extract_item_type(item),
                "status": "missing",
                "error": "采集文件中未找到匹配样本",
            }
        return {
            "id": str(row.get("id") or extract_dataset_item_id(item)),
            "question": str(row.get("question") or question),
            "answer": str(row.get("answer") or ""),
            "contexts": list(row.get("contexts") or []),
            "refs": list(row.get("refs") or []),
            "reference": str(row.get("reference") or ""),
            "type": row.get("type") or extract_item_type(item),
            "status": str(row.get("status") or "missing"),
            "error": row.get("error"),
        }

    return task
