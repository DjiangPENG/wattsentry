"""汇总检索与端到端评测结果，生成 reports/compare.md 的两张表。

只读现有 JSON，不访问网络、不调用模型。缺失数据统一写 N/A，并在表注说明原因。
"""

from __future__ import annotations

import argparse
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = EVAL_DIR.parent
REPO_ROOT = PROJECT_ROOT.parent
DEFAULT_REPORTS_DIR = REPO_ROOT / "reports"
DEFAULT_OUTPUT = DEFAULT_REPORTS_DIR / "compare.md"

NA = "N/A"

RETRIEVAL_SPECS = (
    {"label": "D1 baseline", "file": "baseline.json", "reports_first": False},
    {"label": "u1_function", "file": "u1_function.json", "reports_first": True},
    {"label": "u1_rrf", "file": "u1_rrf.json", "reports_first": True},
    {"label": "u1_dense", "file": "u1_dense.json", "reports_first": True},
)

EXPLICIT_MARKERS = (
    "资料不足",
    "不足以回答",
    "无法回答",
    "未收录",
    "没有相关",
    "不能凭空",
    "暂无相关",
    "无法提供",
)
ROUTING_MARKERS = (
    "咨询",
    "转人工",
    "联系厂商",
    "专业人员",
    "技术人员",
    "厂家",
    "主管部门",
)

REF_MARKER_RE = re.compile(r"\[(ref-[^\]]+)\]")
BEGIN_MARKER = "<!-- BEGIN:{name} -->"
END_MARKER = "<!-- END:{name} -->"


def percentile(values: list[int], ratio: float) -> int | None:
    """最近秩法，与 run_baseline.percentile 保持一致。"""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, math.ceil(ratio * len(ordered)) - 1)
    return ordered[min(rank, len(ordered) - 1)]


def load_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"无法解析 JSON：{path}: {exc}") from exc


def display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def resolve_source(spec: dict, reports_dir: Path, eval_dir: Path) -> dict:
    candidates = []
    if spec["reports_first"]:
        candidates.append(reports_dir / spec["file"])
    candidates.append(eval_dir / spec["file"])

    for path in candidates:
        data = load_json(path)
        if data is not None:
            return {
                "label": spec["label"],
                "path": path,
                "data": data,
                "candidates": candidates,
                "used_fallback": path != candidates[0],
            }
    return {
        "label": spec["label"],
        "path": None,
        "data": None,
        "candidates": candidates,
        "used_fallback": False,
    }


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def retrieval_metrics(data: Any) -> dict:
    if not isinstance(data, dict):
        return _empty_retrieval_metrics()
    results = data.get("results")
    if not isinstance(results, list):
        return _empty_retrieval_metrics()

    answerable_results = [
        item
        for item in results
        if isinstance(item, dict) and item.get("type") == "answerable"
    ]
    summary = data.get("summary")
    declared = summary.get("answerable") if isinstance(summary, dict) else None
    answerable_count = (
        declared
        if isinstance(declared, int) and not isinstance(declared, bool)
        else len(answerable_results)
    )
    hits = sum(1 for item in answerable_results if item.get("hit") is True)

    elapsed = [
        item["elapsed_ms"]
        for item in results
        if isinstance(item, dict) and _is_number(item.get("elapsed_ms"))
    ]
    chars = [
        item["chars"]
        for item in results
        if isinstance(item, dict) and _is_number(item.get("chars"))
    ]

    return {
        "total": len(results),
        "answerable": answerable_count,
        "hits": hits,
        "hit_rate": hits / answerable_count if answerable_count else None,
        "p50": percentile(elapsed, 0.5),
        "p90": percentile(elapsed, 0.9),
        "avg_chars": round(sum(chars) / len(chars), 1) if chars else None,
        "has_elapsed": bool(elapsed),
        "has_chars": bool(chars),
    }


def _empty_retrieval_metrics() -> dict:
    return {
        "total": None,
        "answerable": None,
        "hits": None,
        "hit_rate": None,
        "p50": None,
        "p90": None,
        "avg_chars": None,
        "has_elapsed": False,
        "has_chars": False,
    }


def format_hit(metrics: dict) -> str:
    if metrics["answerable"] is None or metrics["hits"] is None:
        return NA
    if not metrics["answerable"]:
        return NA
    return f"{metrics['hits']}/{metrics['answerable']}"


def format_latency(metrics: dict) -> str:
    if metrics["p50"] is None or metrics["p90"] is None:
        return NA
    return f"{metrics['p50']} / {metrics['p90']} ms"


def format_chars(metrics: dict) -> str:
    return format_number(metrics["avg_chars"])


def format_number(value: Any) -> str:
    if value is None:
        return NA
    return f"{value:.1f}"


def render_retrieval_table(sources: list[dict], generated_at: str) -> str:
    lines = [
        "| 组 | 数据文件 | hit@5 | P50 / P90 | 平均装配 chars |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    notes: list[str] = [f"- 生成时间：{generated_at}。"]

    for source in sources:
        if source["path"] is None:
            candidates = "、".join(f"`{display_path(path)}`" for path in source["candidates"])
            lines.append(f"| {source['label']} | 未找到 | {NA} | {NA} | {NA} |")
            notes.append(f"- {source['label']}：未找到 {candidates}，该行填 {NA}。")
            continue

        metrics = retrieval_metrics(source["data"])
        path_text = f"`{display_path(source['path'])}`"
        if source["used_fallback"]:
            preferred = display_path(source["candidates"][0])
            notes.append(
                f"- {source['label']}：`{preferred}` 不存在，回退使用 "
                f"`{display_path(source['path'])}`。"
            )
        lines.append(
            f"| {source['label']} | {path_text} | {format_hit(metrics)} | "
            f"{format_latency(metrics)} | {format_chars(metrics)} |"
        )

        if metrics["total"] != 40:
            notes.append(
                f"- {source['label']}：结果条数为 {metrics['total']}，不是 40 题。"
            )
        if not metrics["has_elapsed"]:
            notes.append(
                f"- {source['label']}：结果缺少 `elapsed_ms` 字段，P50/P90 为 {NA}。"
            )
        if not metrics["has_chars"]:
            notes.append(
                f"- {source['label']}：结果缺少 `chars` 字段，平均装配 chars 为 {NA}。"
            )

    lines.append("")
    lines.append("<details><summary>表注</summary>")
    lines.append("")
    lines.extend(notes)
    lines.append("")
    lines.append(
        "- 口径：hit@5 = 可答题命中任意 gold 父块的题数 / 可答题数；"
        "P50/P90 为 40 题单题检索耗时的最近秩值；"
        "平均装配 chars 为每题 top-5 父块正文总字符数的平均值。"
    )
    lines.append("- 耗时只适合同机对照，不建议跨机器比较。")
    lines.append("")
    lines.append("</details>")
    return "\n".join(lines)


def normalize_refs(refs: Any) -> dict[str, dict]:
    if isinstance(refs, dict):
        items = []
        for ref_id, item in refs.items():
            if isinstance(item, dict):
                items.append({**item, "refId": item.get("refId", ref_id)})
        return {str(item["refId"]): item for item in items}
    if isinstance(refs, list):
        normalized = {}
        for item in refs:
            if not isinstance(item, dict):
                continue
            ref_id = item.get("refId") or item.get("ref_id") or item.get("id")
            if ref_id is not None:
                normalized[str(ref_id)] = {**item, "refId": str(ref_id)}
        return normalized
    return {}


def cited_ref_ids(answer: Any) -> set[str]:
    if not isinstance(answer, str):
        return set()
    return set(REF_MARKER_RE.findall(answer))


def citation_valid(answer: Any, refs: Any) -> bool:
    if not isinstance(answer, str) or not answer.strip():
        return False
    available = set(normalize_refs(refs))
    return bool(available & cited_ref_ids(answer))


def classify_refusal(question_type: Any, answer: Any) -> str | None:
    text = answer if isinstance(answer, str) else ""
    if question_type == "refusal":
        if any(marker in text for marker in EXPLICIT_MARKERS):
            return "explicit"
        if any(marker in text for marker in ROUTING_MARKERS):
            return "routed"
        return "fabricated"
    if question_type == "answerable":
        if any(marker in text for marker in EXPLICIT_MARKERS):
            return "false_refusal"
        return None
    return None


def refusal_tier(entry: dict) -> str:
    value = entry.get("refusal")
    if value in ("explicit", "routed", "fabricated"):
        return value
    return classify_refusal("refusal", entry.get("answer", "")) or "fabricated"


def is_false_refusal(entry: dict) -> bool:
    if entry.get("refusal") == "false_refusal":
        return True
    return classify_refusal("answerable", entry.get("answer", "")) == "false_refusal"


def e2e_metrics(data: Any) -> dict:
    empty = _empty_e2e_metrics()
    if not isinstance(data, dict):
        return empty
    results = data.get("results")
    if not isinstance(results, list):
        return empty

    entries = [item for item in results if isinstance(item, dict)]
    answerable = [
        item
        for item in entries
        if item.get("type") == "answerable" and not item.get("error")
    ]
    refusal = [
        item
        for item in entries
        if item.get("type") == "refusal" and not item.get("error")
    ]
    errors = sum(1 for item in entries if item.get("error"))

    valid_citations = sum(
        1
        for item in answerable
        if citation_valid(item.get("answer", ""), item.get("refs") or [])
    )
    tiers = {"explicit": 0, "routed": 0, "fabricated": 0}
    for item in refusal:
        tiers[refusal_tier(item)] += 1

    token_values = []
    estimated = 0
    for item in entries:
        usage = item.get("usage")
        if not isinstance(usage, dict):
            continue
        total = usage.get("total_tokens")
        if _is_number(total):
            token_values.append(total)
            if usage.get("estimated") is True:
                estimated += 1

    return {
        "total": len(entries),
        "answerable": len(answerable),
        "refusal": len(refusal),
        "errors": errors,
        "valid_citations": valid_citations,
        "citation_rate": (
            valid_citations / len(answerable) if answerable else None
        ),
        "explicit": tiers["explicit"],
        "routed": tiers["routed"],
        "fabricated": tiers["fabricated"],
        "false_refusals": sum(1 for item in answerable if is_false_refusal(item)),
        "avg_tokens": (
            round(sum(token_values) / len(token_values), 1)
            if token_values
            else None
        ),
        "estimated_usage": estimated,
        "token_samples": len(token_values),
    }


def _empty_e2e_metrics() -> dict:
    return {
        "total": None,
        "answerable": None,
        "refusal": None,
        "errors": None,
        "valid_citations": None,
        "citation_rate": None,
        "explicit": None,
        "routed": None,
        "fabricated": None,
        "false_refusals": None,
        "avg_tokens": None,
        "estimated_usage": None,
        "token_samples": None,
    }


def format_rate(count: Any, total: Any) -> str:
    if count is None or total is None:
        return NA
    if not total:
        return NA
    return f"{count}/{total} ({count / total:.0%})"


def format_ratio(count: Any, total: Any) -> str:
    if count is None or total is None:
        return NA
    return f"{count}/{total}"


def render_e2e_table(path: Path, data: Any, generated_at: str) -> str:
    lines = [
        "| 数据集 | 引用有效率 | explicit | routed | fabricated | 平均 token | 误拒 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    notes: list[str] = [f"- 生成时间：{generated_at}。"]

    if data is None:
        lines.append(f"| u1_e2e | {NA} | {NA} | {NA} | {NA} | {NA} | {NA} |")
        notes.append(
            "- 未采集：`reports/u1_e2e.json` 不存在。本次未执行 "
            "`--dump-answers`（需要评测账号凭据并会调用真实模型），"
            f"端到端快照表整表填 {NA}。"
        )
        notes.append(
            "- 如需刷新，准备账号后运行 "
            "`run_baseline.py --dump-answers --username <账号>`"
            "（密码走 `WATTSENTRY_PASSWORD`），再重跑本脚本。"
        )
    else:
        metrics = e2e_metrics(data)
        lines.append(
            f"| u1_e2e | {format_rate(metrics['valid_citations'], metrics['answerable'])} | "
            f"{metrics['explicit']} | {metrics['routed']} | {metrics['fabricated']} | "
            f"{format_number(metrics['avg_tokens'])} | "
            f"{format_ratio(metrics['false_refusals'], metrics['answerable'])} |"
        )
        notes.append(f"- 数据来源：`{display_path(path)}`。")
        if metrics["errors"]:
            notes.append(
                f"- 有 {metrics['errors']} 题采集失败（HTTP/超时/SSE 错误），"
                "未计入可答题与拒答题分母。"
            )
        if metrics["estimated_usage"]:
            notes.append(
                f"- {metrics['estimated_usage']}/{metrics['token_samples']} 题的 "
                "`usage.estimated=true`，平均 token 含估算值。"
            )

    lines.append("")
    lines.append("<details><summary>表注</summary>")
    lines.append("")
    lines.extend(notes)
    lines.append("")
    lines.append(
        "- 口径：引用有效率 = 可答题中至少引用 1 个真实来源"
        "（`[ref-...]` 能在 `refs` 中找到）的占比。"
    )
    lines.append(
        "- 拒答三档（仅拒答题）：explicit = 明确说明资料不足；"
        "routed = 未明确说明但建议咨询/转人工；fabricated = 两者都没有。"
    )
    lines.append(
        "- 误拒（仅可答题）：回答包含与 explicit 档相同的资料不足表述。"
        "“资料有限但继续回答”不计入误拒。"
    )
    lines.append("- 分档为确定性启发式，不等同于人工判定，结论以人工复核为准。")
    lines.append("")
    lines.append("</details>")
    return "\n".join(lines)


SKELETON = """# 评测对照报告

> 表格由 `agent-service/eval/report.py` 生成；结论与局限由人补充，重跑脚本不会覆盖。

## 1. 检索对照表

<!-- BEGIN:retrieval-table -->
<!-- END:retrieval-table -->

## 2. 端到端快照表

<!-- BEGIN:e2e-table -->
<!-- END:e2e-table -->

## 3. 结论

（待人工补充）

## 4. 局限

（待人工补充）
"""


def replace_block(text: str, name: str, content: str) -> str:
    begin = BEGIN_MARKER.format(name=name)
    end = END_MARKER.format(name=name)
    pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end), re.S)
    replacement = f"{begin}\n{content.strip()}\n{end}"
    updated, count = pattern.subn(replacement, text)
    if count != 1:
        raise ValueError(f"compare.md 中找不到唯一的 {begin} … {end} 标记块")
    return updated


def render_document(
    existing: str | None,
    retrieval_block: str,
    e2e_block: str,
) -> str:
    document = SKELETON if existing is None else existing
    document = replace_block(document, "retrieval-table", retrieval_block)
    document = replace_block(document, "e2e-table", e2e_block)
    return document


def resolve_all(
    reports_dir: Path,
    eval_dir: Path,
) -> list[dict]:
    return [
        resolve_source(spec, reports_dir, eval_dir)
        for spec in RETRIEVAL_SPECS
    ]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORTS_DIR)
    parser.add_argument("--eval-dir", type=Path, default=EVAL_DIR)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    sources = resolve_all(args.reports_dir, args.eval_dir)
    retrieval_block = render_retrieval_table(sources, generated_at)

    e2e_path = args.reports_dir / "u1_e2e.json"
    e2e_data = load_json(e2e_path)
    e2e_block = render_e2e_table(e2e_path, e2e_data, generated_at)

    existing = (
        args.output.read_text(encoding="utf-8")
        if args.output.exists()
        else None
    )
    document = render_document(existing, retrieval_block, e2e_block)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(document, encoding="utf-8")
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
