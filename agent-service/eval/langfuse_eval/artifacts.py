from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Iterable

from eval.langfuse_eval.common import FailureRecorder
from eval.langfuse_eval.constants import (
    ARTIFACT_FILES,
    ATTRIBUTION_CANDIDATES,
    BAD_CASE_COLUMNS,
    BAD_CASE_METRIC_COLUMNS,
    DEEPEVAL_METRIC_KEYS,
    PROJECT_ROOT,
    RAGAS_CSV_COLUMNS,
    RAGAS_CSV_METRIC_COLUMNS,
)
from eval.langfuse_eval.items import extract_question


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _format_csv_metric(value: Any) -> str:
    number = _to_float(value)
    if number is None or math.isnan(number):
        return "NaN"
    return f"{number:.6f}"


def _evaluation_items(evaluations: Any) -> list[tuple[str, Any, Any, Any]]:
    items: list[tuple[str, Any, Any, Any]] = []
    for evaluation in evaluations or []:
        if isinstance(evaluation, dict):
            name = evaluation.get("name")
            value = evaluation.get("value")
            comment = evaluation.get("comment")
            metadata = evaluation.get("metadata")
        else:
            name = getattr(evaluation, "name", None)
            value = getattr(evaluation, "value", None)
            comment = getattr(evaluation, "comment", None)
            metadata = getattr(evaluation, "metadata", None)
        if name:
            items.append((str(name), value, comment, metadata))
    return items


def build_item_records(result: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item_result in getattr(result, "item_results", None) or []:
        item = getattr(item_result, "item", None)
        output = getattr(item_result, "output", None)
        if not isinstance(output, dict):
            output = {}
        item_id = str(output.get("id") or getattr(item, "id", "") or "")
        input_data = getattr(item, "input", None) if item is not None else None
        question = str(
            output.get("question")
            or (
                input_data.get("question")
                if isinstance(input_data, dict)
                else extract_question(item)
                if item is not None
                else ""
            )
            or ""
        )
        evaluations = {
            name: {"value": value, "comment": comment, "metadata": metadata}
            for name, value, comment, metadata in _evaluation_items(
                getattr(item_result, "evaluations", None)
            )
        }
        records.append(
            {
                "id": item_id,
                "question": question,
                "answer": str(output.get("answer") or ""),
                "contexts": list(output.get("contexts") or []),
                "refs": list(output.get("refs") or []),
                "reference": str(output.get("reference") or ""),
                "status": str(output.get("status") or "missing"),
                "error": output.get("error"),
                "trace_id": str(getattr(item_result, "trace_id", None) or ""),
                "evaluations": evaluations,
            }
        )
    return records


def is_record_scorable(record: dict[str, Any]) -> bool:
    if record.get("status") != "ok":
        return False
    if not str(record.get("answer") or "").strip():
        return False
    contexts = record.get("contexts") or []
    return isinstance(contexts, list) and any(
        isinstance(context, str) and context.strip() for context in contexts
    )


def _write_csv(path: Path, columns: Iterable[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns))
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def write_ragas_csv(
    records: list[dict[str, Any]], path: Path
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in records:
        evaluations = record.get("evaluations") or {}
        row: dict[str, Any] = {
            "id": record.get("id", ""),
            "question": record.get("question", ""),
            "answer": record.get("answer", ""),
            "contexts": len(record.get("contexts") or []),
            "trace_id": record.get("trace_id", ""),
        }
        for column, eval_name in RAGAS_CSV_METRIC_COLUMNS.items():
            evaluation = evaluations.get(eval_name)
            row[column] = _format_csv_metric(
                evaluation.get("value") if evaluation is not None else None
            )
        rows.append(row)
    _write_csv(path, RAGAS_CSV_COLUMNS, rows)
    return rows


def write_deepeval_json(
    records: list[dict[str, Any]],
    path: Path,
    failures: FailureRecorder,
) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for record in records:
        evaluations = record.get("evaluations") or {}
        item_id = str(record.get("id") or "")
        entry: dict[str, Any] = {
            "id": item_id,
            "question": record.get("question", ""),
            "answer": record.get("answer", ""),
            "metrics": {},
            "reasons": {},
            "trace_id": record.get("trace_id", ""),
        }
        for key in DEEPEVAL_METRIC_KEYS:
            eval_name = f"deepeval.{key}"
            evaluation = evaluations.get(eval_name)
            failure_reason = failures.get(item_id, eval_name)
            if evaluation is None:
                entry["metrics"][key] = None
                entry["reasons"][key] = failure_reason
                continue
            number = _to_float(evaluation.get("value"))
            comment = evaluation.get("comment")
            if number is None or math.isnan(number):
                entry["metrics"][key] = None
                entry["reasons"][key] = (
                    failure_reason
                    or (str(comment) if comment else None)
                    or "指标为 NaN"
                )
            else:
                entry["metrics"][key] = number
                entry["reasons"][key] = (
                    str(comment) if comment not in (None, "") else failure_reason
                )
        payload.append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def summarize_contexts(refs: list[Any]) -> str:
    parts: list[str] = []
    for index, ref in enumerate(refs or [], start=1):
        if not isinstance(ref, dict):
            continue
        number = ref.get("number", index)
        content = " ".join(str(ref.get("content") or "").split())
        parts.append(f"[{number}] {content[:120]}")
    return "；".join(parts)


def _attribution(record: dict[str, Any], triggered: list[tuple[str, str]]) -> str:
    if record.get("status") != "ok" or any(kind == "error" for _, kind in triggered):
        return "采集或评测异常"
    categories: set[str] = set()
    for eval_name, _ in triggered:
        if eval_name in ("ragas.context_precision", "ragas.context_recall"):
            categories.add("检索漏召回或排序问题")
        elif eval_name in ("ragas.faithfulness", "deepeval.faithfulness"):
            categories.add("上下文噪声或逻辑问题")
        elif eval_name in ("ragas.answer_relevancy", "deepeval.answer_relevancy"):
            categories.add("提示词或回答风格问题")
    if len(categories) == 1:
        candidate = next(iter(categories))
        if candidate in ATTRIBUTION_CANDIDATES:
            return candidate
    return "待人工复核"


def collect_bad_cases(
    records: list[dict[str, Any]],
    *,
    threshold: float,
    active_metrics: Iterable[str],
    failures: FailureRecorder,
) -> list[dict[str, Any]]:
    active = set(active_metrics)
    cases: list[dict[str, Any]] = []
    for record in records:
        item_id = str(record.get("id") or "")
        evaluations = record.get("evaluations") or {}
        triggered: list[tuple[str, str]] = []
        reasons: list[str] = []
        metric_values: dict[str, str] = {}
        for column, eval_name in BAD_CASE_METRIC_COLUMNS.items():
            evaluation = evaluations.get(eval_name)
            number = _to_float(evaluation.get("value")) if evaluation else None
            metric_values[column] = _format_csv_metric(number)
            if eval_name not in active:
                continue
            failure_reason = failures.get(item_id, eval_name)
            if evaluation is None:
                reason = failure_reason or (
                    f"status={record.get('status')}"
                    + (f": {record.get('error')}" if record.get("error") else "")
                ) or "未产生评分"
                triggered.append((eval_name, "error"))
                reasons.append(reason)
                continue
            comment = evaluation.get("comment")
            if number is None or math.isnan(number):
                reason = failure_reason or (
                    str(comment) if comment not in (None, "") else "指标为 NaN"
                )
                triggered.append((eval_name, "error"))
                reasons.append(reason)
            elif number < threshold:
                reason = (
                    str(comment)
                    if comment not in (None, "")
                    else f"{eval_name}={number:.4f} 低于阈值 {threshold}"
                )
                triggered.append((eval_name, "low"))
                reasons.append(reason)
        if not triggered:
            continue
        low_metrics = ";".join(eval_name for eval_name, _ in triggered)
        unique_reasons = list(dict.fromkeys(reason for reason in reasons if reason))
        reason_text = "；".join(unique_reasons)
        row = {
            "id": item_id,
            "question": record.get("question", ""),
            "answer": record.get("answer", ""),
            **metric_values,
            "low_metrics": low_metrics,
            "reason": reason_text,
            "context_summary": summarize_contexts(record.get("refs") or []),
            "attribution": _attribution(record, triggered),
        }
        cases.append(row)
    return cases


def write_bad_cases_csv(cases: list[dict[str, Any]], path: Path) -> None:
    _write_csv(path, BAD_CASE_COLUMNS, cases)


def file_sha256(path: Path) -> str | None:
    file_path = Path(path)
    if not file_path.exists():
        return None
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def seed_item_count(seed_path: Path) -> int | None:
    path = Path(seed_path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    items = data.get("items")
    return len(items) if isinstance(items, list) else None


def _metric_stats(
    records: list[dict[str, Any]], metric_name: str
) -> tuple[list[float], int]:
    values: list[float] = []
    for record in records:
        evaluation = (record.get("evaluations") or {}).get(metric_name)
        if evaluation is None:
            continue
        number = _to_float(evaluation.get("value"))
        if number is None or math.isnan(number):
            continue
        values.append(number)
    return values, len(values)


def render_report(
    records: list[dict[str, Any]],
    *,
    bad_cases: list[dict[str, Any]],
    mode: str,
    run_name: str,
    threshold: float,
    judge_model: str,
    generator_model: str,
    dataset_name: str,
    seed_path: Path,
    collected_file: Path,
    active_metrics: Iterable[str],
    generated_at: str | None = None,
) -> str:
    active = set(active_metrics)
    generated = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    seed_sha = file_sha256(seed_path) or "N/A"
    collected_sha = file_sha256(collected_file) or "N/A"
    seed_count = seed_item_count(seed_path)
    scorable = sum(1 for record in records if is_record_scorable(record))
    skipped = len(records) - scorable
    nan_count = 0
    for record in records:
        for metric_name in active:
            evaluation = (record.get("evaluations") or {}).get(metric_name)
            number = _to_float(evaluation.get("value")) if evaluation else None
            if number is None or math.isnan(number):
                nan_count += 1

    lines: list[str] = [
        "# 回答质量评测报告",
        "",
        "## 基本信息",
        "",
        f"- 生成时间：{generated}",
        f"- run_name：{run_name}",
        f"- mode：{mode}",
        f"- 数据集：{dataset_name}",
        f"- seed 文件：{Path(seed_path).as_posix()}（条数 {seed_count if seed_count is not None else 'N/A'}，sha256 {seed_sha}）",
        f"- 采集文件：{Path(collected_file).as_posix()}（条数 {len(records)}，sha256 {collected_sha}）",
        f"- 采集来源：Langfuse 数据集 {dataset_name} items，经后端 /api/v1/chat SSE 采集",
        f"- judge 模型：{judge_model}",
        f"- 生成侧模型标签（CHAT_MODEL，仅标签）：{generator_model}",
        f"- 有效样本 n：{scorable}",
        f"- 跳过样本数：{skipped}",
        f"- NaN 指标值数：{nan_count}",
        f"- bad_case_threshold：{threshold}（课程/项目默认阈值，不是官方统一标准；生产环境需用人工标注校准）",
    ]
    if mode == "ragas":
        lines.append("- 未运行框架：DeepEval（mode=ragas）")
    elif mode == "deepeval":
        lines.append("- 未运行框架：Ragas（mode=deepeval）")

    lines.extend(
        [
            "",
            "## 指标统计",
            "",
            "| 指标 | 均值 | 中位数 | 及格率 | 有效 n | 备注 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    all_metrics = [
        "ragas.faithfulness",
        "ragas.context_precision",
        "ragas.context_recall",
        "ragas.answer_relevancy",
        "deepeval.answer_relevancy",
        "deepeval.faithfulness",
    ]
    for metric_name in all_metrics:
        if metric_name not in active:
            if metric_name.startswith("deepeval.") and mode == "ragas":
                note = "未运行（DeepEval）"
            elif metric_name.startswith("ragas.") and mode == "deepeval":
                note = "未运行（Ragas）"
            elif metric_name == "ragas.answer_relevancy":
                note = "未配置（DASHSCOPE_API_KEY）"
            else:
                note = "未运行"
            lines.append(f"| {metric_name} | N/A | N/A | N/A | 0 | {note} |")
            continue
        values, valid_n = _metric_stats(records, metric_name)
        if not values:
            lines.append(f"| {metric_name} | N/A | N/A | N/A | 0 | 无有效值 |")
            continue
        passed = sum(1 for value in values if value >= threshold)
        mean_value = sum(values) / len(values)
        lines.append(
            f"| {metric_name} | {mean_value:.4f} | {median(values):.4f} | "
            f"{passed / valid_n:.2%} | {valid_n} | |"
        )

    lines.extend(["", "## 低分与 Bad Case 摘要", ""])
    lines.append(
        f"共 {len(bad_cases)} 条 Bad Case，明细见 `{ARTIFACT_FILES['bad_cases_csv']}`。"
    )
    if bad_cases:
        lines.append("")
        for case in bad_cases[:10]:
            lines.append(f"- {case['id']}：{case['low_metrics']}")
    else:
        lines.append("- 无")

    replay_python = (
        ".venv-eval/bin/python"
        if (PROJECT_ROOT / ".venv-eval").exists()
        else ".venv/bin/python"
    )
    lines.extend(
        [
            "",
            "## 复跑命令",
            "",
            "```bash",
            "cd agent-service",
            f"{replay_python} -X utf8 -m eval.run_qa_eval \\",
            f"  --mode {mode} --run-name {run_name} \\",
            f"  --collected-file {Path(collected_file).as_posix()} \\",
            f"  --bad-case-threshold {threshold}",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def write_report(
    records: list[dict[str, Any]],
    *,
    bad_cases: list[dict[str, Any]],
    mode: str,
    run_name: str,
    threshold: float,
    judge_model: str,
    generator_model: str,
    dataset_name: str,
    seed_path: Path,
    collected_file: Path,
    active_metrics: Iterable[str],
    output_path: Path,
    generated_at: str | None = None,
) -> str:
    document = render_report(
        records,
        bad_cases=bad_cases,
        mode=mode,
        run_name=run_name,
        threshold=threshold,
        judge_model=judge_model,
        generator_model=generator_model,
        dataset_name=dataset_name,
        seed_path=seed_path,
        collected_file=collected_file,
        active_metrics=active_metrics,
        generated_at=generated_at,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(document, encoding="utf-8")
    return document
