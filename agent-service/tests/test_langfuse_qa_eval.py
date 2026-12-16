import asyncio
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from langfuse import Evaluation

from eval.langfuse_eval.collector import (
    CollectError,
    collect_dataset,
    load_seed_evidence,
    run_collect,
)
from eval.langfuse_eval.common import FailureRecorder
from eval.langfuse_eval.constants import BAD_CASE_COLUMNS, RAGAS_CSV_COLUMNS
from eval.langfuse_eval.deepeval_eval import (
    build_deepeval_evaluators,
    create_deepeval_metrics,
    make_deepeval_evaluator,
)
from eval.langfuse_eval.ragas_eval import (
    build_ragas_evaluators,
    create_ragas_metrics,
    make_ragas_evaluator,
    ragas_metric_keys,
)
from eval.langfuse_eval.runner import default_run_name, run_eval
from eval.langfuse_eval.task import (
    CollectedFileError,
    build_task,
    is_scorable_output,
    load_collected_rows,
)
from eval.run_qa_eval import parse_args


class _Response:
    def __init__(self, status_code=200, payload=None, text="", lines=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text
        self.lines = lines or []

    def json(self):
        return self._payload

    def iter_lines(self):
        return iter(self.lines)


class _StreamContext:
    def __init__(self, response):
        self.response = response

    def __enter__(self):
        return self.response

    def __exit__(self, *args):
        return False


def sse_lines(answer, refs=None, errors=None):
    lines = []
    if answer is not None:
        lines.extend(
            ["event: message", f"data: {json.dumps(answer, ensure_ascii=False)}", ""]
        )
    if refs is not None:
        lines.extend(
            [
                "event: additional_info",
                f"data: {json.dumps(refs, ensure_ascii=False)}",
                "",
            ]
        )
    for error in errors or []:
        lines.extend(["event: error", f"data: {json.dumps(error, ensure_ascii=False)}", ""])
    lines.extend(["event: done", "data: {}", ""])
    return lines


class FakeHTTP:
    def __init__(self, responses=None, fail_thread=False, login_status=200):
        self.cookies = {}
        self.responses = responses or {}
        self.fail_thread = fail_thread
        self.login_status = login_status
        self.requests = []

    def get(self, url):
        self.requests.append(("GET", url))
        return _Response(200, {"csrf_token": "csrf-token"})

    def post(self, url, **kwargs):
        self.requests.append(("POST", url))
        if url == "/api/v1/auth/login":
            return _Response(self.login_status, {"ok": True}, text="login failed")
        if url == "/api/v1/chat-threads":
            if self.fail_thread:
                raise RuntimeError("thread boom")
            return _Response(200, {"id": "thread-1"})
        raise AssertionError(f"unexpected POST {url}")

    def stream(self, method, url, **kwargs):
        message = kwargs["json"]["message"]
        behavior = self.responses.get(
            message, sse_lines("默认回答", {"ref-1": {"content": "默认上下文", "number": 1}})
        )
        if isinstance(behavior, Exception):
            raise behavior
        return _StreamContext(_Response(200, lines=behavior))

    def close(self):
        return None


def _write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )
    return path


def _collected_row(**overrides):
    row = {
        "id": "item-1",
        "question": "Q1",
        "answer": "A1",
        "contexts": ["上下文 C1"],
        "refs": [{"number": 1, "content": "上下文 C1"}],
        "reference": "证据 R1",
        "type": "answerable",
        "status": "ok",
        "error": None,
    }
    row.update(overrides)
    return row


def _settings_obj(**overrides):
    settings_obj = SimpleNamespace(
        eval=SimpleNamespace(
            judge_model="deepseek-flash",
            deepseek_base_url="https://api.deepseek.com",
            dashscope_embed_model="text-embedding-v4",
            dashscope_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        ),
        llm=SimpleNamespace(api_key="judge-key", chat_model="gen-model"),  # pragma: allowlist secret
        rag=SimpleNamespace(dashscope_api_key=None),
    )
    for key, value in overrides.items():
        setattr(settings_obj, key, value)
    return settings_obj


def test_ragas_and_deepeval_dependencies_are_lazy_imported():
    import subprocess

    code = (
        "import sys; sys.path.insert(0, '.'); "
        "import eval.langfuse_eval.runner; "
        "print('ragas' in sys.modules, 'deepeval' in sys.modules)"
    )
    output = subprocess.check_output(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    ).strip()
    assert output == "False False"


def test_cli_parse_args_defaults_and_rejects_bad_mode(capsys):
    args = parse_args(["--mode", "all"])

    assert args.mode == "all"
    assert args.bad_case_threshold == 0.7
    assert args.collected_file.name == "collected.jsonl"
    assert args.run_name is None

    with pytest.raises(SystemExit) as exc_info:
        parse_args(["--mode", "ragas,deepeval"])
    assert exc_info.value.code == 2
    err = capsys.readouterr().err
    assert "collect" in err and "ragas" in err and "deepeval" in err and "all" in err

    with pytest.raises(SystemExit):
        parse_args(["--mode", "ragas", "--bad-case-threshold", "1.5"])
    with pytest.raises(SystemExit):
        parse_args(["--mode", "ragas", "--limit", "0"])


def test_collect_file_preconditions(tmp_path):
    missing = tmp_path / "missing.jsonl"
    with pytest.raises(CollectedFileError, match="collect"):
        load_collected_rows(missing)

    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n", encoding="utf-8")
    with pytest.raises(CollectedFileError):
        load_collected_rows(empty)

    invalid = _write_jsonl(
        tmp_path / "invalid.jsonl",
        [_collected_row(status="error", answer="", contexts=[], error="boom")],
    )
    with pytest.raises(CollectedFileError, match="有效样本"):
        load_collected_rows(invalid)


def test_load_collected_rows_and_precondition_does_not_call_langfuse(tmp_path):
    rows = [_collected_row()]
    path = _write_jsonl(tmp_path / "collected.jsonl", rows)
    assert load_collected_rows(path) == rows

    class Client:
        def __init__(self):
            self.dataset_called = False
            self.flush_called = False

        def get_dataset(self, name):
            self.dataset_called = True
            raise AssertionError("should not be called")

        def flush(self):
            self.flush_called = True

    client = Client()
    with pytest.raises(CollectedFileError):
        run_eval(
            mode="ragas",
            collected_file=tmp_path / "missing.jsonl",
            output_dir=tmp_path / "out",
            client=client,
            settings_obj=_settings_obj(),
        )
    assert client.dataset_called is False
    assert client.flush_called is False


def test_collect_dataset_writes_rows_with_reference_and_status(tmp_path):
    seed_path = tmp_path / "seed.json"
    seed_path.write_text(
        json.dumps(
            {
                "items": [
                    {"id": "i1", "evidence": "原文证据一"},
                    {"id": "i2", "evidence": ""},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert load_seed_evidence(seed_path) == {"i1": "原文证据一"}
    assert load_seed_evidence(tmp_path / "no-seed.json") == {}

    items = [
        SimpleNamespace(
            id="i1", input={"question": "Q1"}, metadata={"type": "answerable"}
        ),
        SimpleNamespace(id="i2", input={"question": "Q2"}, metadata={}),
        SimpleNamespace(id="i3", input={"question": "Qerr"}, metadata={}),
        SimpleNamespace(id="i4", input={"question": "Qnoctx"}, metadata={}),
        SimpleNamespace(id="i5", input={"question": "Qboom"}, metadata={}),
    ]
    dataset = SimpleNamespace(items=items)
    langfuse_client = SimpleNamespace(get_dataset=lambda name: dataset)
    http = FakeHTTP(
        responses={
            "Q1": sse_lines("回答一", {"ref-1": {"content": "上下文1", "number": 1}}),
            "Q2": sse_lines("回答二", {"ref-a": {"content": "上下文2", "number": 2}, "ref-b": {"content": "上下文0", "number": 1}}),
            "Qerr": sse_lines("部分回答", None, errors=["SSE 失败"]),
            "Qnoctx": sse_lines("无引用回答", None),
            "Qboom": RuntimeError("stream boom"),
        }
    )
    collected = tmp_path / "sub" / "collected.jsonl"

    rows = collect_dataset(
        langfuse_client,
        dataset_name="wattsentry-retrieval-v1",
        seed_path=seed_path,
        collected_file=collected,
        http_client=http,
        headers={"X-CSRF-Token": "csrf-token"},
        timeout=10,
    )

    assert [row["id"] for row in rows] == ["i1", "i2", "i3", "i4", "i5"]
    assert rows[0]["status"] == "ok"
    assert rows[0]["reference"] == "原文证据一"
    assert rows[0]["answer"] == "回答一"
    assert rows[0]["contexts"] == ["上下文1"]
    assert rows[0]["type"] == "answerable"
    assert rows[1]["reference"] == ""
    assert rows[1]["contexts"] == ["上下文0", "上下文2"]
    assert rows[2]["status"] == "error"
    assert "SSE 失败" in rows[2]["error"]
    assert rows[3]["status"] == "no_context"
    assert rows[3]["answer"] == "无引用回答"
    assert rows[3]["contexts"] == []
    assert rows[4]["status"] == "error"
    assert "stream boom" in rows[4]["error"]

    on_disk = [
        json.loads(line)
        for line in collected.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert on_disk == rows
    assert all(
        set(row) >= {"id", "question", "answer", "contexts", "refs", "reference", "status", "error"}
        for row in rows
    )


def test_collect_limit_and_empty_answer_and_credentials(tmp_path):
    seed_path = tmp_path / "seed.json"
    seed_path.write_text('{"items": []}', encoding="utf-8")
    items = [
        SimpleNamespace(id="i1", input={"question": "Q1"}, metadata={}),
        SimpleNamespace(id="i2", input={"question": "empty"}, metadata={}),
    ]
    dataset = SimpleNamespace(items=items)
    langfuse_client = SimpleNamespace(get_dataset=lambda name: dataset)
    http = FakeHTTP(responses={"empty": sse_lines("", {"ref": {"content": "c"}})})
    rows = collect_dataset(
        langfuse_client,
        dataset_name="ds",
        seed_path=seed_path,
        collected_file=tmp_path / "c.jsonl",
        http_client=http,
        headers={},
        timeout=5,
        limit=2,
    )
    assert rows[0]["status"] == "ok"
    assert rows[1]["status"] == "error"
    assert rows[1]["error"] == "回答为空"

    limited = collect_dataset(
        langfuse_client,
        dataset_name="ds",
        seed_path=seed_path,
        collected_file=tmp_path / "limited.jsonl",
        http_client=http,
        headers={},
        timeout=5,
        limit=1,
    )
    assert [row["id"] for row in limited] == ["i1"]

    with pytest.raises(CollectError, match="username"):
        run_collect(
            langfuse_client,
            dataset_name="ds",
            seed_path=seed_path,
            collected_file=tmp_path / "x.jsonl",
            base_url="http://127.0.0.1:8300",
            username=None,
            password=None,
            timeout=5,
        )


def test_run_collect_uses_injected_http_client(tmp_path):
    seed_path = tmp_path / "seed.json"
    seed_path.write_text('{"items": []}', encoding="utf-8")
    items = [SimpleNamespace(id="i1", input={"question": "Q1"}, metadata={})]
    langfuse_client = SimpleNamespace(
        get_dataset=lambda name: SimpleNamespace(items=items)
    )
    http = FakeHTTP()
    rows = run_collect(
        langfuse_client,
        dataset_name="ds",
        seed_path=seed_path,
        collected_file=tmp_path / "c.jsonl",
        base_url="http://127.0.0.1:8300",
        username="u",
        password="p",  # pragma: allowlist secret
        timeout=5,
        http_client_factory=lambda: http,
    )
    assert rows[0]["status"] == "ok"
    assert ("GET", "/api/v1/auth/csrf") in http.requests


def test_task_matching_priority_and_missing(tmp_path):
    rows = [
        _collected_row(id="item-1", question="Q1", status="ok"),
        _collected_row(
            id="item-2",
            question="Q2",
            status="no_context",
            contexts=[],
            refs=[],
            error="无检索上下文",
        ),
        _collected_row(
            id="item-3",
            question="Q3",
            status="error",
            answer="",
            contexts=[],
            refs=[],
            error="boom",
        ),
        _collected_row(
            id="item-4",
            question="Q4",
            status="ok",
            type="refusal",
            reference="",
        ),
    ]
    task = build_task(rows)

    def run(item):
        return asyncio.run(task(item=item))

    by_item_id = run(
        SimpleNamespace(id="item-1", input={"question": "ignored"}, metadata={})
    )
    assert by_item_id["id"] == "item-1"
    assert by_item_id["status"] == "ok"
    assert is_scorable_output(by_item_id)

    by_metadata_id = run(
        SimpleNamespace(id="", input={"question": "other"}, metadata={"id": "item-2"})
    )
    assert by_metadata_id["id"] == "item-2"
    assert by_metadata_id["status"] == "no_context"
    assert not is_scorable_output(by_metadata_id)

    by_input_id = run(
        SimpleNamespace(
            id=None, input={"id": "item-3", "question": "Q3"}, metadata={}
        )
    )
    assert by_input_id["id"] == "item-3"
    assert by_input_id["status"] == "error"

    by_question = run(
        SimpleNamespace(id="unknown", input={"question": "Q4"}, metadata={})
    )
    assert by_question["id"] == "item-4"
    assert by_question["type"] == "refusal"
    assert is_scorable_output(by_question)

    missing = run(
        SimpleNamespace(id="nope", input={"question": "not here"}, metadata={})
    )
    assert missing["status"] == "missing"
    assert missing["answer"] == ""
    assert missing["contexts"] == []
    assert missing["id"] == "nope"

    assert is_scorable_output(
        {"status": "ok", "answer": "A", "contexts": ["C"], "reference": ""}
    )
    assert not is_scorable_output(
        {"status": "ok", "answer": "  ", "contexts": ["C"]}
    )
    assert not is_scorable_output(
        {"status": "ok", "answer": "A", "contexts": []}
    )


def test_ragas_metric_keys_depend_on_dashscope_key():
    assert ragas_metric_keys(None) == (
        "faithfulness",
        "context_precision",
        "context_recall",
    )
    assert ragas_metric_keys("") == (
        "faithfulness",
        "context_precision",
        "context_recall",
    )
    assert ragas_metric_keys("dash-key") == (
        "faithfulness",
        "context_precision",
        "context_recall",
        "answer_relevancy",
    )


def _ragas_factories(record):
    def async_openai(**kwargs):
        record["openai"].append(kwargs)
        return SimpleNamespace(client_kwargs=kwargs)

    def llm_factory(model, **kwargs):
        record["llm"].append((model, kwargs))
        return "LLM"

    def embedding_factory(**kwargs):
        record["emb"].append(kwargs)
        return "EMB"

    def metric_cls(name):
        def build(**kwargs):
            record["metrics"].append((name, kwargs))
            return SimpleNamespace(name=name, kwargs=kwargs)

        return build

    return {
        "async_openai": async_openai,
        "llm_factory": llm_factory,
        "embedding_factory": embedding_factory,
        "Faithfulness": metric_cls("faithfulness"),
        "ContextPrecision": metric_cls("context_precision"),
        "ContextRecall": metric_cls("context_recall"),
        "AnswerRelevancy": metric_cls("answer_relevancy"),
    }


def test_create_ragas_metrics_configures_llm_and_optional_embeddings():
    record = {"openai": [], "llm": [], "emb": [], "metrics": []}
    metrics = create_ragas_metrics(
        judge_model="judge-x",
        deepseek_api_key="deepseek-key",  # pragma: allowlist secret
        deepseek_base_url="https://judge.example.com",
        dashscope_api_key=None,
        dashscope_embed_model="text-embedding-v4",
        dashscope_base_url="https://dash.example.com",
        factories=_ragas_factories(record),
    )
    assert set(metrics) == {"faithfulness", "context_precision", "context_recall"}
    assert record["openai"] == [
        {
            "api_key": "deepseek-key",  # pragma: allowlist secret
            "base_url": "https://judge.example.com",
            "timeout": 180,
            "max_retries": 3,
        }
    ]
    assert record["llm"][0][0] == "judge-x"
    assert record["llm"][0][1]["provider"] == "openai"
    assert record["llm"][0][1]["max_tokens"] == 16384
    assert record["emb"] == []

    with_embed_record = {"openai": [], "llm": [], "emb": [], "metrics": []}
    with_embed = create_ragas_metrics(
        judge_model="judge-x",
        deepseek_api_key="deepseek-key",  # pragma: allowlist secret
        deepseek_base_url="https://judge.example.com",
        dashscope_api_key="dash-key",  # pragma: allowlist secret
        dashscope_embed_model="text-embedding-v4",
        dashscope_base_url="https://dash.example.com",
        factories=_ragas_factories(with_embed_record),
    )
    assert "answer_relevancy" in with_embed
    assert len(with_embed_record["openai"]) == 2
    assert with_embed_record["openai"][1] == {
        "api_key": "dash-key",  # pragma: allowlist secret
        "base_url": "https://dash.example.com",
    }
    assert with_embed_record["emb"][0]["provider"] == "openai"
    assert with_embed_record["emb"][0]["model"] == "text-embedding-v4"
    answer_metric = dict(with_embed_record["metrics"])["answer_relevancy"]
    assert answer_metric["llm"] == "LLM"
    assert answer_metric["embeddings"] == "EMB"


class FakeRagasMetric:
    def __init__(self, name, value=0.8, reason="good", error=None):
        self.name = name
        self.value = value
        self.reason = reason
        self.error = error
        self.calls = []

    async def ascore(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(value=self.value, reason=self.reason)


def _valid_output(**overrides):
    output = {
        "id": "i1",
        "question": "问题？",
        "answer": "回答",
        "contexts": ["上下文一", "上下文二"],
        "reference": "参考",
        "status": "ok",
        "error": None,
        "type": "answerable",
    }
    output.update(overrides)
    return output


@pytest.mark.parametrize(
    ("key", "expected_kwargs"),
    [
        (
            "faithfulness",
            {
                "user_input": "问题？",
                "response": "回答",
                "retrieved_contexts": ["上下文一", "上下文二"],
            },
        ),
        (
            "context_precision",
            {
                "user_input": "问题？",
                "reference": "参考",
                "retrieved_contexts": ["上下文一", "上下文二"],
            },
        ),
        (
            "context_recall",
            {
                "user_input": "问题？",
                "retrieved_contexts": ["上下文一", "上下文二"],
                "reference": "参考",
            },
        ),
        (
            "answer_relevancy",
            {"user_input": "问题？", "response": "回答"},
        ),
    ],
)
def test_ragas_evaluator_names_and_ascore_arguments(key, expected_kwargs):
    metric = FakeRagasMetric(key, value=0.75, reason="判分理由")
    recorder = FailureRecorder()
    evaluator = make_ragas_evaluator(key, metric, "judge-x", recorder)

    evaluation = asyncio.run(
        evaluator(input={"question": "问题？"}, output=_valid_output())
    )

    assert isinstance(evaluation, Evaluation)
    assert evaluation.name == f"ragas.{key}"
    assert evaluation.value == 0.75
    assert evaluation.comment == "判分理由"
    assert evaluation.metadata == {"framework": "ragas", "judge_model": "judge-x"}
    assert metric.calls == [expected_kwargs]


def test_ragas_evaluator_handles_failure_nan_missing_reference_and_status():
    output = _valid_output()

    error_metric = FakeRagasMetric(
        "faithfulness", error=RuntimeError("judge down")
    )
    recorder = FailureRecorder()
    evaluator = make_ragas_evaluator(
        "faithfulness", error_metric, "judge-x", recorder
    )
    assert asyncio.run(evaluator(input={}, output=output)) is None
    assert "judge down" in recorder.get("i1", "ragas.faithfulness")

    nan_metric = FakeRagasMetric("faithfulness", value=float("nan"), reason="nan")
    recorder = FailureRecorder()
    evaluator = make_ragas_evaluator("faithfulness", nan_metric, "judge-x", recorder)
    assert asyncio.run(evaluator(input={}, output=output)) is None
    assert "NaN" in recorder.get("i1", "ragas.faithfulness")

    precision_metric = FakeRagasMetric("context_precision")
    recorder = FailureRecorder()
    evaluator = make_ragas_evaluator(
        "context_precision", precision_metric, "judge-x", recorder
    )
    assert (
        asyncio.run(evaluator(input={}, output=_valid_output(reference=""))) is None
    )
    assert precision_metric.calls == []
    assert "reference" in recorder.get("i1", "ragas.context_precision")

    faithfulness_metric = FakeRagasMetric("faithfulness", value=0.9)
    evaluator = make_ragas_evaluator(
        "faithfulness", faithfulness_metric, "judge-x", FailureRecorder()
    )
    assert (
        asyncio.run(evaluator(input={}, output=_valid_output(reference=""))).value
        == 0.9
    )

    skipped_metric = FakeRagasMetric("faithfulness")
    skipped = make_ragas_evaluator(
        "faithfulness", skipped_metric, "judge-x", FailureRecorder()
    )
    assert (
        asyncio.run(
            skipped(input={}, output=_valid_output(status="no_context", contexts=[]))
        )
        is None
    )
    assert skipped_metric.calls == []

    refusal_metric = FakeRagasMetric("faithfulness", value=0.6)
    refusal = make_ragas_evaluator(
        "faithfulness", refusal_metric, "judge-x", FailureRecorder()
    )
    assert (
        asyncio.run(
            refusal(input={}, output=_valid_output(type="refusal"))
        ).value
        == 0.6
    )


def test_build_ragas_evaluators_with_injected_metrics():
    metrics = {
        "faithfulness": FakeRagasMetric("faithfulness"),
        "context_precision": FakeRagasMetric("context_precision"),
        "context_recall": FakeRagasMetric("context_recall"),
        "answer_relevancy": FakeRagasMetric("answer_relevancy"),
    }
    evaluators, names = build_ragas_evaluators(
        judge_model="judge-x",
        deepseek_api_key="k",  # pragma: allowlist secret
        deepseek_base_url="https://judge.example.com",
        dashscope_api_key="dash",  # pragma: allowlist secret
        dashscope_embed_model="text-embedding-v4",
        dashscope_base_url="https://dash.example.com",
        failure_recorder=FailureRecorder(),
        metrics=metrics,
    )
    assert len(evaluators) == 4
    assert names == [
        "ragas.faithfulness",
        "ragas.context_precision",
        "ragas.context_recall",
        "ragas.answer_relevancy",
    ]


def _deepeval_factories(record):
    record.setdefault("metrics", [])

    def openai_model(**kwargs):
        record["model"] = kwargs
        return "JUDGE"

    def metric_cls(name):
        def build(**kwargs):
            record["metrics"].append((name, kwargs))
            return f"metric-{name}"

        return build

    return {
        "OpenAIModel": openai_model,
        "LLMTestCase": lambda **kwargs: kwargs,
        "AnswerRelevancyMetric": metric_cls("answer_relevancy"),
        "FaithfulnessMetric": metric_cls("faithfulness"),
    }


def test_create_deepeval_metrics_configures_judge_and_threshold():
    record = {}
    metrics = create_deepeval_metrics(
        judge_model="judge-x",
        deepseek_api_key="deepseek-key",  # pragma: allowlist secret
        deepseek_base_url="https://judge.example.com",
        threshold=0.7,
        factories=_deepeval_factories(record),
    )
    assert record["model"] == {
        "model": "judge-x",
        "api_key": "deepseek-key",  # pragma: allowlist secret
        "base_url": "https://judge.example.com",
        "temperature": 0,
    }
    by_name = dict(record["metrics"])
    for name in ("answer_relevancy", "faithfulness"):
        assert by_name[name] == {
            "threshold": 0.7,
            "model": "JUDGE",
            "include_reason": True,
        }
    assert set(metrics) == {"answer_relevancy", "faithfulness"}


class FakeDeepMetric:
    def __init__(self, score=0.8, reason="good", error=None):
        self.score = score
        self.reason = reason
        self.error = error
        self.cases = []

    async def a_measure(self, case):
        self.cases.append(case)
        if self.error:
            raise self.error


@pytest.mark.parametrize("key", ["answer_relevancy", "faithfulness"])
def test_deepeval_evaluator_constructs_case_and_evaluation(key):
    metric = FakeDeepMetric(score=0.8, reason="deepeval reason")
    recorder = FailureRecorder()
    case_calls = []

    def case_factory(**kwargs):
        case_calls.append(kwargs)
        return kwargs

    evaluator = make_deepeval_evaluator(
        key,
        metric,
        "judge-x",
        0.7,
        recorder,
        case_factory=case_factory,
    )
    evaluation = asyncio.run(evaluator(input={}, output=_valid_output()))

    assert case_calls == [
        {
            "input": "问题？",
            "actual_output": "回答",
            "retrieval_context": ["上下文一", "上下文二"],
            "expected_output": "参考",
        }
    ]
    assert metric.cases == case_calls
    assert isinstance(evaluation, Evaluation)
    assert evaluation.name == f"deepeval.{key}"
    assert evaluation.value == 0.8
    assert evaluation.comment == "deepeval reason"
    assert evaluation.metadata == {"framework": "deepeval", "judge_model": "judge-x"}


def test_deepeval_evaluator_failure_none_nan_and_status():
    output = _valid_output()
    case_factory = lambda **kwargs: kwargs

    error_metric = FakeDeepMetric(error=RuntimeError("judge down"))
    recorder = FailureRecorder()
    evaluator = make_deepeval_evaluator(
        "faithfulness",
        error_metric,
        "judge-x",
        0.7,
        recorder,
        case_factory=case_factory,
    )
    assert asyncio.run(evaluator(input={}, output=output)) is None
    assert "judge down" in recorder.get("i1", "deepeval.faithfulness")

    none_metric = FakeDeepMetric(score=None)
    recorder = FailureRecorder()
    evaluator = make_deepeval_evaluator(
        "faithfulness", none_metric, "judge-x", 0.7, recorder, case_factory=case_factory
    )
    assert asyncio.run(evaluator(input={}, output=output)) is None
    assert "None" in recorder.get("i1", "deepeval.faithfulness")

    nan_metric = FakeDeepMetric(score=float("nan"))
    recorder = FailureRecorder()
    evaluator = make_deepeval_evaluator(
        "faithfulness", nan_metric, "judge-x", 0.7, recorder, case_factory=case_factory
    )
    assert asyncio.run(evaluator(input={}, output=output)) is None
    assert "NaN" in recorder.get("i1", "deepeval.faithfulness")

    skipped_metric = FakeDeepMetric()
    evaluator = make_deepeval_evaluator(
        "faithfulness",
        skipped_metric,
        "judge-x",
        0.7,
        FailureRecorder(),
        case_factory=case_factory,
    )
    assert (
        asyncio.run(
            evaluator(input={}, output=_valid_output(status="error", answer=""))
        )
        is None
    )
    assert skipped_metric.cases == []

    refusal_metric = FakeDeepMetric(score=0.9)
    evaluator = make_deepeval_evaluator(
        "answer_relevancy",
        refusal_metric,
        "judge-x",
        0.7,
        FailureRecorder(),
        case_factory=case_factory,
    )
    assert (
        asyncio.run(
            evaluator(input={}, output=_valid_output(type="refusal"))
        ).value
        == 0.9
    )


def test_build_deepeval_evaluators_with_injected_metrics():
    metrics = {
        "answer_relevancy": FakeDeepMetric(),
        "faithfulness": FakeDeepMetric(),
    }
    evaluators, names = build_deepeval_evaluators(
        judge_model="judge-x",
        deepseek_api_key="k",  # pragma: allowlist secret
        deepseek_base_url="https://judge.example.com",
        threshold=0.7,
        failure_recorder=FailureRecorder(),
        metrics=metrics,
        case_factory=lambda **kwargs: kwargs,
    )
    assert len(evaluators) == 2
    assert names == ["deepeval.answer_relevancy", "deepeval.faithfulness"]


class FakeDataset:
    def __init__(self, items):
        self.items = items
        self.calls = []

    def run_experiment(self, **kwargs):
        self.calls.append(kwargs)
        task = kwargs["task"]
        evaluators = kwargs["evaluators"]

        async def run_all():
            results = []
            for index, item in enumerate(self.items):
                output = await task(item=item)
                evaluations = []
                for evaluator in evaluators:
                    result = await evaluator(
                        input=getattr(item, "input", None),
                        output=output,
                        expected_output=getattr(item, "expected_output", None),
                        metadata=getattr(item, "metadata", None),
                    )
                    if isinstance(result, list):
                        evaluations.extend(result)
                    elif result is not None:
                        evaluations.append(result)
                results.append(
                    SimpleNamespace(
                        item=item,
                        output=output,
                        trace_id=f"trace-{index + 1}",
                        evaluations=evaluations,
                    )
                )
            return results

        item_results = asyncio.run(run_all())
        return SimpleNamespace(
            name=kwargs.get("name"),
            run_name=kwargs.get("run_name"),
            experiment_id="exp-1",
            experiment_url=None,
            item_results=item_results,
            run_evaluations=[],
        )


class FakeLangfuseClient:
    def __init__(self, dataset):
        self.dataset = dataset
        self.get_dataset_calls = []
        self.flush_calls = 0

    def get_dataset(self, name):
        self.get_dataset_calls.append(name)
        return self.dataset

    def flush(self):
        self.flush_calls += 1


def _fake_ragas_builder(settings_obj, recorder):
    async def evaluator(**kwargs):
        return Evaluation(
            name="ragas.faithfulness",
            value=0.9,
            comment="ragas ok",
            metadata={"framework": "ragas", "judge_model": settings_obj.eval.judge_model},
        )

    return [evaluator], ["ragas.faithfulness"]


def _fake_deepeval_builder(settings_obj, recorder, threshold):
    async def evaluator(**kwargs):
        return Evaluation(
            name="deepeval.faithfulness",
            value=0.6,
            comment="deepeval low",
            metadata={"framework": "deepeval", "judge_model": settings_obj.eval.judge_model},
        )

    return [evaluator], ["deepeval.faithfulness"]


def _runner_fixture(tmp_path, item_count=1, rows=None):
    collected_file = _write_jsonl(
        tmp_path / "collected.jsonl",
        rows
        if rows is not None
        else [
            _collected_row(id=f"item-{i}", question=f"Q{i}", answer=f"A{i}")
            for i in range(1, item_count + 1)
        ],
    )
    seed_path = tmp_path / "seed.json"
    seed_path.write_text(
        json.dumps({"items": [{"id": "item-1", "evidence": "证据"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    items = [
        SimpleNamespace(
            id=f"item-{i}",
            input={"question": f"Q{i}"},
            expected_output=None,
            metadata={"id": f"item-{i}"},
        )
        for i in range(1, item_count + 1)
    ]
    dataset = FakeDataset(items)
    client = FakeLangfuseClient(dataset)
    return collected_file, seed_path, dataset, client


def test_run_eval_all_attaches_both_evaluators_in_single_experiment(tmp_path):
    collected_file, seed_path, dataset, client = _runner_fixture(tmp_path)
    output_dir = tmp_path / "out"

    summary = run_eval(
        mode="all",
        run_name="run-all",
        collected_file=collected_file,
        seed_path=seed_path,
        output_dir=output_dir,
        threshold=0.7,
        client=client,
        settings_obj=_settings_obj(),
        ragas_builder=_fake_ragas_builder,
        deepeval_builder=_fake_deepeval_builder,
    )

    assert len(dataset.calls) == 1
    call = dataset.calls[0]
    assert len(call["evaluators"]) == 2
    assert call["name"] == "qa-eval-all"
    assert call["run_name"] == "run-all"
    assert call["metadata"] == {
        "trigger": "cli",
        "mode": "all",
        "run_name": "run-all",
        "collected_file": collected_file.as_posix(),
        "bad_case_threshold": 0.7,
        "judge_model": "deepseek-flash",
    }
    assert client.flush_calls == 1
    assert client.get_dataset_calls == ["wattsentry-retrieval-v1"]

    evaluations = summary["records"][0]["evaluations"]
    assert set(evaluations) == {"ragas.faithfulness", "deepeval.faithfulness"}
    assert summary["active_metrics"] == ["ragas.faithfulness", "deepeval.faithfulness"]

    for name in ("ragas_qa.csv", "deepeval_qa.json", "bad_cases.csv", "report_qa.md"):
        assert (output_dir / name).exists()
    with (output_dir / "ragas_qa.csv").open(encoding="utf-8") as handle:
        header = next(csv.reader(handle))
    assert tuple(header) == RAGAS_CSV_COLUMNS
    deepeval_payload = json.loads(
        (output_dir / "deepeval_qa.json").read_text(encoding="utf-8")
    )
    assert deepeval_payload[0]["metrics"]["faithfulness"] == 0.6
    assert deepeval_payload[0]["reasons"]["faithfulness"] == "deepeval low"
    report = (output_dir / "report_qa.md").read_text(encoding="utf-8")
    assert "run-all" in report
    with (output_dir / "bad_cases.csv").open(encoding="utf-8") as handle:
        bad_header = next(csv.reader(handle))
    assert tuple(bad_header) == BAD_CASE_COLUMNS


@pytest.mark.parametrize("mode", ["ragas", "deepeval"])
def test_run_eval_single_framework_mode_routes_and_reports_unrun(tmp_path, mode):
    collected_file, seed_path, dataset, client = _runner_fixture(tmp_path)
    output_dir = tmp_path / f"out-{mode}"

    summary = run_eval(
        mode=mode,
        run_name=f"run-{mode}",
        collected_file=collected_file,
        seed_path=seed_path,
        output_dir=output_dir,
        client=client,
        settings_obj=_settings_obj(),
        ragas_builder=_fake_ragas_builder,
        deepeval_builder=_fake_deepeval_builder,
    )

    assert len(dataset.calls) == 1
    assert len(dataset.calls[0]["evaluators"]) == 1
    assert dataset.calls[0]["metadata"]["mode"] == mode
    assert summary["active_metrics"] == [f"{mode}.faithfulness"]
    assert client.flush_calls == 1

    report = (output_dir / "report_qa.md").read_text(encoding="utf-8")
    if mode == "ragas":
        assert "未运行框架：DeepEval（mode=ragas）" in report
        payload = json.loads((output_dir / "deepeval_qa.json").read_text(encoding="utf-8"))
        assert payload[0]["metrics"] == {
            "answer_relevancy": None,
            "faithfulness": None,
        }
    else:
        assert "未运行框架：Ragas（mode=deepeval）" in report
        with (output_dir / "ragas_qa.csv").open(encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        assert rows[0]["faithfulness"] == "NaN"
        assert rows[0]["trace_id"] == "trace-1"


def test_run_eval_limit_and_default_run_name(tmp_path):
    collected_file, seed_path, dataset, client = _runner_fixture(tmp_path, item_count=2)
    fixed = datetime(2026, 12, 16, 1, 2, 3, tzinfo=timezone.utc)
    report_name = default_run_name("all", now=fixed)
    assert "all" in report_name
    assert "20261216-010203" in report_name

    summary = run_eval(
        mode="ragas",
        collected_file=collected_file,
        seed_path=seed_path,
        output_dir=tmp_path / "out-limit",
        limit=1,
        client=client,
        settings_obj=_settings_obj(),
        ragas_builder=_fake_ragas_builder,
        deepeval_builder=_fake_deepeval_builder,
    )
    assert len(summary["records"]) == 1
    call = dataset.calls[0]
    assert call["run_name"].startswith("qa-eval-ragas-")
    assert call["metadata"]["run_name"] == call["run_name"]
