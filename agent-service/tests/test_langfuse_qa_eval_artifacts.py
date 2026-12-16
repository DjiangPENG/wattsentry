import csv
import json
from types import SimpleNamespace

from langfuse import Evaluation

from eval.langfuse_eval.artifacts import (
    build_item_records,
    collect_bad_cases,
    file_sha256,
    render_report,
    summarize_contexts,
    write_bad_cases_csv,
    write_deepeval_json,
    write_ragas_csv,
    write_report,
)
from eval.langfuse_eval.common import FailureRecorder
from eval.langfuse_eval.constants import BAD_CASE_COLUMNS, RAGAS_CSV_COLUMNS

RAGAS_ACTIVE = [
    "ragas.faithfulness",
    "ragas.context_precision",
    "ragas.context_recall",
    "ragas.answer_relevancy",
]
DEEPEVAL_ACTIVE = ["deepeval.answer_relevancy", "deepeval.faithfulness"]
ALL_ACTIVE = RAGAS_ACTIVE + DEEPEVAL_ACTIVE


def _eval(value, comment=""):
    return {"value": value, "comment": comment, "metadata": None}


def _record(
    item_id="i1",
    *,
    question="问题？",
    answer="回答",
    contexts=("上下文一", "上下文二"),
    refs=None,
    status="ok",
    error=None,
    trace_id="trace-1",
    evaluations=None,
):
    return {
        "id": item_id,
        "question": question,
        "answer": answer,
        "contexts": list(contexts),
        "refs": refs
        if refs is not None
        else [{"number": 1, "content": "上下文一"}],
        "reference": "参考",
        "status": status,
        "error": error,
        "trace_id": trace_id,
        "evaluations": evaluations or {},
    }


def _all_high_evaluations():
    return {
        "ragas.faithfulness": _eval(0.9, "ragas faithful"),
        "ragas.context_precision": _eval(0.9, "ragas precision"),
        "ragas.context_recall": _eval(0.9, "ragas recall"),
        "ragas.answer_relevancy": _eval(0.9, "ragas relevant"),
        "deepeval.answer_relevancy": _eval(0.9, "deepeval relevant"),
        "deepeval.faithfulness": _eval(0.9, "deepeval faithful"),
    }


def test_build_item_records_extracts_output_and_evaluations():
    item = SimpleNamespace(id="item-1", input={"question": "问题？"})
    evaluation = Evaluation(
        name="ragas.faithfulness",
        value=0.8,
        comment="ok",
        metadata={"framework": "ragas"},
    )
    result = SimpleNamespace(
        item_results=[
            SimpleNamespace(
                item=item,
                output=_record(item_id="item-1", evaluations={}) | {"refs": []},
                trace_id="trace-9",
                evaluations=[evaluation],
            )
        ]
    )

    records = build_item_records(result)

    assert records[0]["id"] == "item-1"
    assert records[0]["question"] == "问题？"
    assert records[0]["trace_id"] == "trace-9"
    assert records[0]["evaluations"]["ragas.faithfulness"]["value"] == 0.8
    assert records[0]["evaluations"]["ragas.faithfulness"]["comment"] == "ok"


def test_write_ragas_csv_columns_counts_nan_and_trace(tmp_path):
    records = [
        _record(
            "i1",
            trace_id="trace-a",
            evaluations={
                "ragas.faithfulness": _eval(0.8),
                "ragas.context_precision": _eval(0.7),
                "ragas.context_recall": _eval(float("nan")),
            },
        ),
        _record("i2", contexts=("only",), trace_id="trace-b", evaluations={}),
    ]
    path = tmp_path / "ragas_qa.csv"

    write_ragas_csv(records, path)

    with path.open(encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        assert tuple(reader.fieldnames) == RAGAS_CSV_COLUMNS
    assert rows[0] == {
        "id": "i1",
        "question": "问题？",
        "answer": "回答",
        "contexts": "2",
        "faithfulness": "0.800000",
        "context_precision": "0.700000",
        "context_recall": "NaN",
        "answer_relevancy": "NaN",
        "trace_id": "trace-a",
    }
    assert rows[1]["contexts"] == "1"
    assert rows[1]["faithfulness"] == "NaN"
    assert rows[1]["trace_id"] == "trace-b"


def test_write_deepeval_json_metrics_reasons_null_and_failures(tmp_path):
    failures = FailureRecorder()
    failures.record("i1", "deepeval.faithfulness", "judge timeout")
    records = [
        _record(
            "i1",
            trace_id="trace-1",
            evaluations={
                "deepeval.answer_relevancy": _eval(0.8, "切题"),
                "deepeval.faithfulness": _eval(float("nan"), "nan reason"),
            },
        ),
        _record("i2", trace_id="trace-2", evaluations={}),
        _record(
            "i3",
            evaluations={"deepeval.faithfulness": _eval(0.5, "低分说明")},
        ),
    ]
    path = tmp_path / "deepeval_qa.json"

    write_deepeval_json(records, path, failures)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert len(payload) == 3
    assert payload[0] == {
        "id": "i1",
        "question": "问题？",
        "answer": "回答",
        "metrics": {"answer_relevancy": 0.8, "faithfulness": None},
        "reasons": {"answer_relevancy": "切题", "faithfulness": "judge timeout"},
        "trace_id": "trace-1",
    }
    assert payload[1]["metrics"] == {"answer_relevancy": None, "faithfulness": None}
    assert payload[1]["reasons"] == {"answer_relevancy": None, "faithfulness": None}
    assert payload[2]["metrics"]["faithfulness"] == 0.5
    assert payload[2]["reasons"]["faithfulness"] == "低分说明"
    assert payload[2]["metrics"]["answer_relevancy"] is None


def test_summarize_contexts_truncates_120_chars():
    long_content = "甲" * 150
    summary = summarize_contexts(
        [
            {"number": 1, "content": long_content},
            {"number": 2, "content": "短内容"},
        ]
    )
    assert "[1] " + "甲" * 120 in summary
    assert "甲" * 121 not in summary
    assert "[2] 短内容" in summary


def test_bad_case_threshold_boundary_and_single_row_per_sample():
    failures = FailureRecorder()
    records = [
        _record(
            "ok-boundary",
            evaluations={
                name: _eval(0.7, "边界")
                for name in ALL_ACTIVE
            },
        ),
        _record(
            "multi-low",
            evaluations=_all_high_evaluations()
            | {
                "ragas.faithfulness": _eval(0.5, "ragas faith low"),
                "deepeval.faithfulness": _eval(0.6, "deepeval faith low"),
            },
        ),
    ]

    cases = collect_bad_cases(
        records, threshold=0.7, active_metrics=ALL_ACTIVE, failures=failures
    )

    assert [case["id"] for case in cases] == ["multi-low"]
    case = cases[0]
    assert case["low_metrics"] == "ragas.faithfulness;deepeval.faithfulness"
    assert "ragas faith low" in case["reason"]
    assert "deepeval faith low" in case["reason"]
    assert case["ragas_faithfulness"] == "0.500000"
    assert case["deepeval_faithfulness"] == "0.600000"
    assert case["ragas_context_precision"] == "0.900000"
    assert case["attribution"] == "上下文噪声或逻辑问题"


def test_bad_cases_nan_failure_error_and_attributions():
    failures = FailureRecorder()
    failures.record("missing-eval", "ragas.context_recall", "recall timeout")
    records = [
        _record(
            "nan-metric",
            evaluations=_all_high_evaluations()
            | {"ragas.faithfulness": _eval(float("nan"), "nan reason")},
        ),
        _record(
            "missing-eval",
            evaluations=_all_high_evaluations()
            | {"ragas.faithfulness": _eval(0.9)},
        )
        | {"evaluations": {
            "ragas.faithfulness": _eval(0.9),
            "ragas.context_precision": _eval(0.9),
            "ragas.answer_relevancy": _eval(0.9),
            "deepeval.answer_relevancy": _eval(0.9),
            "deepeval.faithfulness": _eval(0.9),
        }},
        _record(
            "retrieval-low",
            evaluations=_all_high_evaluations()
            | {"ragas.context_precision": _eval(0.4, "precision low")},
        ),
        _record(
            "style-low",
            evaluations=_all_high_evaluations()
            | {"ragas.answer_relevancy": _eval(0.4, "off topic")},
        ),
        _record(
            "capture-error",
            status="error",
            answer="",
            contexts=(),
            error="HTTP 500",
            evaluations={},
        ),
        _record(
            "multi-category",
            evaluations=_all_high_evaluations()
            | {
                "ragas.faithfulness": _eval(0.5, "faith low"),
                "deepeval.answer_relevancy": _eval(0.5, "answer low"),
            },
        ),
    ]

    cases = collect_bad_cases(
        records, threshold=0.7, active_metrics=ALL_ACTIVE, failures=failures
    )
    by_id = {case["id"]: case for case in cases}

    assert set(by_id) == {
        "nan-metric",
        "missing-eval",
        "retrieval-low",
        "style-low",
        "capture-error",
        "multi-category",
    }
    assert "nan reason" in by_id["nan-metric"]["reason"]
    assert by_id["nan-metric"]["attribution"] == "采集或评测异常"
    assert "ragas.context_recall" in by_id["missing-eval"]["low_metrics"]
    assert "recall timeout" in by_id["missing-eval"]["reason"]
    assert by_id["retrieval-low"]["attribution"] == "检索漏召回或排序问题"
    assert by_id["style-low"]["attribution"] == "提示词或回答风格问题"
    assert by_id["capture-error"]["attribution"] == "采集或评测异常"
    assert "status=error" in by_id["capture-error"]["reason"]
    assert "HTTP 500" in by_id["capture-error"]["reason"]
    assert by_id["multi-category"]["attribution"] == "待人工复核"


def test_bad_cases_only_consider_active_framework():
    failures = FailureRecorder()
    record = _record(
        "ragas-only",
        evaluations={
            "ragas.faithfulness": _eval(0.9),
            "ragas.context_precision": _eval(0.9),
            "ragas.context_recall": _eval(0.9),
            "ragas.answer_relevancy": _eval(0.9),
        },
    )
    cases = collect_bad_cases(
        [record],
        threshold=0.7,
        active_metrics=RAGAS_ACTIVE,
        failures=failures,
    )
    assert cases == []


def test_write_bad_cases_csv_has_fixed_columns(tmp_path):
    cases = collect_bad_cases(
        [
            _record(
                "i1",
                refs=[{"number": 1, "content": "甲" * 130}],
                evaluations=_all_high_evaluations()
                | {"ragas.faithfulness": _eval(0.5, "low")},
            )
        ],
        threshold=0.7,
        active_metrics=ALL_ACTIVE,
        failures=FailureRecorder(),
    )
    path = tmp_path / "bad_cases.csv"

    write_bad_cases_csv(cases, path)

    with path.open(encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        assert tuple(reader.fieldnames) == BAD_CASE_COLUMNS
    assert rows[0]["low_metrics"] == "ragas.faithfulness"
    assert rows[0]["context_summary"].startswith("[1] " + "甲" * 20)
    assert "甲" * 121 not in rows[0]["context_summary"]


def test_render_and_write_report_contains_required_fields(tmp_path):
    seed_path = tmp_path / "seed.json"
    seed_path.write_text(
        json.dumps(
            {
                "items": [
                    {"id": "i1", "evidence": "证据一"},
                    {"id": "i2", "evidence": "证据二"},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    collected_file = tmp_path / "collected.jsonl"
    collected_file.write_text(
        "\n".join(
            [
                json.dumps(_record("i1"), ensure_ascii=False),
                json.dumps(
                    _record("i2", status="error", answer="", contexts=(), error="boom"),
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    records = [
        _record("i1", trace_id="t1", evaluations=_all_high_evaluations()),
        _record(
            "i2",
            status="error",
            answer="",
            contexts=(),
            error="boom",
            trace_id="t2",
            evaluations={},
        ),
    ]
    bad_cases = collect_bad_cases(
        records,
        threshold=0.7,
        active_metrics=ALL_ACTIVE,
        failures=FailureRecorder(),
    )
    report_path = tmp_path / "report_qa.md"
    document = write_report(
        records,
        bad_cases=bad_cases,
        mode="all",
        run_name="run-report",
        threshold=0.7,
        judge_model="judge-model-x",
        generator_model="gen-model-y",
        dataset_name="wattsentry-retrieval-v1",
        seed_path=seed_path,
        collected_file=collected_file,
        active_metrics=ALL_ACTIVE,
        output_path=report_path,
        generated_at="2026-12-16T00:00:00+00:00",
    )

    assert report_path.read_text(encoding="utf-8") == document
    assert "2026-12-16T00:00:00+00:00" in document
    assert "run-report" in document
    assert "mode：all" in document
    assert "wattsentry-retrieval-v1" in document
    assert seed_path.as_posix() in document
    assert "条数 2" in document
    assert file_sha256(seed_path) in document
    assert collected_file.as_posix() in document
    assert file_sha256(collected_file) in document
    assert "judge-model-x" in document
    assert "gen-model-y" in document
    assert "有效样本 n：1" in document
    assert "跳过样本数：1" in document
    assert "NaN 指标值数：" in document
    assert "bad_case_threshold：0.7" in document
    assert "不是官方统一标准" in document
    assert "人工标注校准" in document
    assert "| ragas.faithfulness | 0.9000 | 0.9000 | 100.00% | 1 |" in document
    assert "bad_cases.csv" in document
    assert "i2" in document
    assert "--mode all" in document
    assert "未运行框架" not in document


def test_render_report_notes_unrun_framework_and_unconfigured_metric(tmp_path):
    seed_path = tmp_path / "seed.json"
    seed_path.write_text('{"items": []}', encoding="utf-8")
    collected_file = tmp_path / "c.jsonl"
    collected_file.write_text("", encoding="utf-8")
    records = [
        _record(
            "i1",
            evaluations={
                "ragas.faithfulness": _eval(0.9),
                "ragas.context_precision": _eval(0.8),
                "ragas.context_recall": _eval(0.85),
            },
        )
    ]
    document = render_report(
        records,
        bad_cases=[],
        mode="ragas",
        run_name="run-ragas",
        threshold=0.7,
        judge_model="judge-x",
        generator_model="gen-y",
        dataset_name="wattsentry-retrieval-v1",
        seed_path=seed_path,
        collected_file=collected_file,
        active_metrics=["ragas.faithfulness", "ragas.context_precision", "ragas.context_recall"],
        generated_at="2026-12-16T00:00:00+00:00",
    )
    assert "未运行框架：DeepEval（mode=ragas）" in document
    assert "| deepeval.answer_relevancy | N/A | N/A | N/A | 0 | 未运行（DeepEval） |" in document
    assert "| ragas.answer_relevancy | N/A | N/A | N/A | 0 | 未配置（DASHSCOPE_API_KEY） |" in document
    assert "无" in document
