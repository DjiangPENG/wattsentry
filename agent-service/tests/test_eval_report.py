import importlib.util
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORT_SCRIPT = PROJECT_ROOT / "eval" / "report.py"
RUN_BASELINE_SCRIPT = PROJECT_ROOT / "eval" / "run_baseline.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


report = _load("eval_report_under_test", REPORT_SCRIPT)
run_baseline = _load("run_baseline_report_under_test", RUN_BASELINE_SCRIPT)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _retrieval_payload(results: list[dict], answerable: int | None = None) -> dict:
    summary = {}
    if answerable is not None:
        summary["answerable"] = answerable
    return {"summary": summary, "results": results}


def test_percentile_matches_run_baseline():
    values = [5, 1, 9, 3, 7, 2, 8, 4, 6, 10]
    for ratio in (0.5, 0.9):
        assert report.percentile(values, ratio) == run_baseline.percentile(
            values, ratio
        )
    assert report.percentile([], 0.5) is None


def test_resolve_source_prefers_reports_then_falls_back(tmp_path):
    reports_dir = tmp_path / "reports"
    eval_dir = tmp_path / "eval"
    spec = {"label": "u1_dense", "file": "u1_dense.json", "reports_first": True}

    _write_json(eval_dir / "u1_dense.json", {"results": [{"id": "eval"}]})
    source = report.resolve_source(spec, reports_dir, eval_dir)
    assert source["path"] == eval_dir / "u1_dense.json"
    assert source["used_fallback"] is True

    _write_json(reports_dir / "u1_dense.json", {"results": [{"id": "report"}]})
    source = report.resolve_source(spec, reports_dir, eval_dir)
    assert source["path"] == reports_dir / "u1_dense.json"
    assert source["used_fallback"] is False

    spec_missing = {"label": "x", "file": "missing.json", "reports_first": True}
    source = report.resolve_source(spec_missing, reports_dir, eval_dir)
    assert source["path"] is None
    assert source["data"] is None


def test_retrieval_metrics_computes_hits_latency_and_chars():
    payload = _retrieval_payload(
        [
            {"id": "q1", "type": "answerable", "hit": True, "elapsed_ms": 10, "chars": 100},
            {"id": "q2", "type": "answerable", "hit": False, "elapsed_ms": 20, "chars": 200},
            {"id": "q3", "type": "refusal", "hit": None, "elapsed_ms": 30, "chars": 300},
        ],
        answerable=2,
    )
    metrics = report.retrieval_metrics(payload)
    assert metrics["hits"] == 1
    assert metrics["answerable"] == 2
    assert metrics["p50"] == 20
    assert metrics["p90"] == 30
    assert metrics["avg_chars"] == 200.0
    assert metrics["has_elapsed"] is True
    assert metrics["has_chars"] is True


def test_retrieval_metrics_missing_fields_are_none():
    payload = _retrieval_payload(
        [{"id": "q1", "type": "answerable", "hit": True}],
        answerable=1,
    )
    metrics = report.retrieval_metrics(payload)
    assert metrics["hits"] == 1
    assert metrics["p50"] is None
    assert metrics["p90"] is None
    assert metrics["avg_chars"] is None
    assert metrics["has_elapsed"] is False
    assert metrics["has_chars"] is False


def test_retrieval_table_marks_na_and_notes():
    full = _retrieval_payload(
        [{"id": "q1", "type": "answerable", "hit": True, "elapsed_ms": 10, "chars": 100}],
        answerable=1,
    )
    partial = _retrieval_payload(
        [{"id": "q1", "type": "answerable", "hit": True}],
        answerable=1,
    )
    sources = [
        {
            "label": "full",
            "path": PROJECT_ROOT / "eval" / "full.json",
            "data": full,
            "candidates": [PROJECT_ROOT / "eval" / "full.json"],
            "used_fallback": False,
        },
        {
            "label": "partial",
            "path": PROJECT_ROOT / "eval" / "partial.json",
            "data": partial,
            "candidates": [PROJECT_ROOT / "eval" / "partial.json"],
            "used_fallback": False,
        },
        {
            "label": "missing",
            "path": None,
            "data": None,
            "candidates": [PROJECT_ROOT / "reports" / "missing.json"],
            "used_fallback": False,
        },
    ]
    table = report.render_retrieval_table(sources, "2026-01-01T00:00:00+00:00")
    assert "| 组 | 数据文件 | hit@5 | P50 / P90 | 平均装配 chars |" in table
    assert "1/1" in table
    assert "10 / 10 ms" in table
    assert table.count("N/A") >= 4
    assert "未找到" in table
    assert "缺少 `elapsed_ms`" in table
    assert "缺少 `chars`" in table


def test_classify_refusal_tiers_and_false_refusal():
    assert report.classify_refusal("refusal", "现有资料不足以回答该问题") == "explicit"
    assert report.classify_refusal("refusal", "建议咨询厂商或专业人员") == "routed"
    assert report.classify_refusal("refusal", "处理步骤如下：先断电。") == "fabricated"
    assert report.classify_refusal("answerable", "资料不足，无法回答") == "false_refusal"
    assert (
        report.classify_refusal(
            "answerable",
            "资料有限（low_evidence），但根据 [ref-a-001] 可确认液位低于 MIN 时需补液。",
        )
        is None
    )


def test_citation_valid_matches_ref_ids():
    assert report.citation_valid("见 [ref-a-001]", {"ref-a-001": {"number": 1}})
    assert report.citation_valid("见 [ref-a-001]", [{"refId": "ref-a-001"}])
    assert not report.citation_valid("见 [ref-a-002]", [{"refId": "ref-a-001"}])
    assert not report.citation_valid("", [{"refId": "ref-a-001"}])


def test_e2e_metrics_counts_and_excludes_errors():
    payload = {
        "results": [
            {
                "id": "q1",
                "type": "answerable",
                "answer": "见 [ref-a-001]",
                "refs": [{"refId": "ref-a-001", "number": 1}],
                "usage": {"total_tokens": 100, "estimated": False},
            },
            {
                "id": "q2",
                "type": "answerable",
                "answer": "没有引用",
                "refs": [],
                "usage": {"total_tokens": 200, "estimated": True},
            },
            {"id": "q3", "type": "refusal", "answer": "现有资料不足以回答"},
            {"id": "q4", "type": "refusal", "answer": "建议咨询厂商"},
            {"id": "q5", "type": "refusal", "answer": "步骤如下……"},
            {"id": "q6", "type": "answerable", "answer": "", "error": "HTTP 500"},
        ]
    }
    metrics = report.e2e_metrics(payload)
    assert metrics["answerable"] == 2
    assert metrics["refusal"] == 3
    assert metrics["errors"] == 1
    assert metrics["valid_citations"] == 1
    assert metrics["citation_rate"] == 0.5
    assert metrics["explicit"] == 1
    assert metrics["routed"] == 1
    assert metrics["fabricated"] == 1
    assert metrics["false_refusals"] == 0
    assert metrics["avg_tokens"] == 150.0
    assert metrics["estimated_usage"] == 1
    assert metrics["token_samples"] == 2


def test_e2e_table_missing_data_is_na():
    table = report.render_e2e_table(
        PROJECT_ROOT / "reports" / "u1_e2e.json",
        None,
        "2026-01-01T00:00:00+00:00",
    )
    assert "未采集" in table
    assert table.count("N/A") >= 1
    assert "引用有效率" in table


def test_e2e_table_with_data():
    data = {
        "results": [
            {
                "id": "q1",
                "type": "answerable",
                "answer": "见 [ref-a-001]",
                "refs": [{"refId": "ref-a-001", "number": 1}],
                "usage": {"total_tokens": 100, "estimated": False},
            },
            {"id": "q2", "type": "refusal", "answer": "现有资料不足以回答"},
        ]
    }
    table = report.render_e2e_table(
        PROJECT_ROOT / "reports" / "u1_e2e.json",
        data,
        "2026-01-01T00:00:00+00:00",
    )
    assert "1/1 (100%)" in table
    assert "| u1_e2e | 1/1 (100%) | 1 | 0 | 0 | 100.0 | 0/1 |" in table


def test_replace_block_preserves_human_sections():
    existing = (
        "# 报告\n\n"
        "<!-- BEGIN:retrieval-table -->\n旧表\n<!-- END:retrieval-table -->\n\n"
        "## 3. 结论\n\n人工结论\n\n"
        "<!-- BEGIN:e2e-table -->\n旧表二\n<!-- END:e2e-table -->\n\n"
        "## 4. 局限\n\n人工局限\n"
    )
    document = report.render_document(existing, "新表", "新表二")
    assert "新表" in document
    assert "新表二" in document
    assert "旧表" not in document
    assert "人工结论" in document
    assert "人工局限" in document


def test_render_document_requires_both_markers():
    existing = (
        "# 报告\n\n"
        "<!-- BEGIN:retrieval-table -->\n旧表\n<!-- END:retrieval-table -->\n"
    )
    with pytest.raises(ValueError, match="e2e-table"):
        report.render_document(existing, "新表", "新表二")


def test_skeleton_has_conclusion_and_limitation_placeholders():
    document = report.render_document(None, "检索表", "端到端表")
    assert "## 3. 结论" in document
    assert "## 4. 局限" in document
    assert "（待人工补充）" in document


def test_parse_args_defaults_keep_retrieval_mode():
    args = run_baseline.parse_args(["--validate-only"])
    assert args.dump_answers is False
    assert args.base_url == "http://127.0.0.1:8300"
    assert args.e2e_output == run_baseline.DEFAULT_E2E_OUTPUT

    e2e_args = run_baseline.parse_args(["--dump-answers", "--username", "tester"])
    assert e2e_args.dump_answers is True
    assert e2e_args.username == "tester"


def test_collect_sse_merges_messages_refs_usage_and_errors():
    lines = [
        "event: message",
        "data: 第一段",
        "",
        "event: message",
        'data: "第二段"',
        "",
        "event: additional_info",
        'data: {"ref-a-001": {"number": 1, "source": "文档 A"}}',
        "",
        "event: additional_info",
        'data: {"ref-b-002": {"number": 2, "source": "文档 B"}}',
        "",
        "event: usage",
        'data: {"total_tokens": 10, "estimated": false}',
        "",
        "event: error",
        "data: boom",
        "",
        "event: usage",
        'data: {"total_tokens": 12, "estimated": true}',
        "",
        "event: done",
        "data: [DONE]",
        "",
    ]
    result = run_baseline.collect_sse(lines)
    assert result["answer"] == "第一段第二段"
    assert set(result["refs"]) == {"ref-a-001", "ref-b-002"}
    assert result["refs"]["ref-a-001"]["refId"] == "ref-a-001"
    assert result["usage"] == {"total_tokens": 12, "estimated": True}
    assert result["errors"] == ["boom"]


class _FakeResponse:
    def __init__(self, status_code=200, lines=(), payload=None, text=""):
        self.status_code = status_code
        self._lines = list(lines)
        self._payload = payload
        self.text = text

    def iter_lines(self):
        return iter(self._lines)

    def json(self):
        return self._payload


class _FakeStream:
    def __init__(self, response):
        self.response = response

    def __enter__(self):
        return self.response

    def __exit__(self, _exc_type, _exc, _tb):
        return False


class _FakeClient:
    def __init__(self, response):
        self.response = response
        self.stream_kwargs = None

    def stream(self, *_args, **kwargs):
        self.stream_kwargs = kwargs
        return _FakeStream(self.response)


def test_collect_answer_records_http_error():
    client = _FakeClient(_FakeResponse(status_code=500))
    result = run_baseline.collect_answer(
        client,
        {"X-CSRF-Token": "t"},
        "thread-1",
        "问题",
        timeout=1.0,
    )
    assert result["answer"] == ""
    assert result["errors"] == ["HTTP 500"]


def test_build_e2e_payload_structure_and_no_judge():
    entries = [
        {
            "id": "q1",
            "type": "answerable",
            "answer": "见 [ref-a-001]",
            "refs": [{"refId": "ref-a-001", "number": 1}],
            "refusal": None,
            "usage": {"total_tokens": 10, "estimated": False},
            "elapsed_ms": 1,
            "error": None,
        },
        {
            "id": "q2",
            "type": "refusal",
            "answer": "现有资料不足以回答",
            "refs": [],
            "refusal": "explicit",
            "usage": None,
            "elapsed_ms": 2,
            "error": None,
        },
    ]
    payload = run_baseline.build_e2e_payload(
        entries,
        "http://127.0.0.1:8300",
        generated_at="2026-01-01T00:00:00+00:00",
    )
    assert payload["mode"] == "e2e"
    assert payload["counts"] == {
        "total": 2,
        "answerable": 1,
        "refusal": 1,
        "errors": 0,
    }
    assert payload["summary"]["citation_rate"] == 1.0
    assert payload["summary"]["explicit"] == 1
    assert all(
        {"answer", "refs", "refusal", "usage"} <= set(item)
        for item in payload["results"]
    )
    assert "judge" not in json.dumps(payload, ensure_ascii=False).lower()
