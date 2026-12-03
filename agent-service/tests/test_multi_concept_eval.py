import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVAL_SCRIPT = PROJECT_ROOT / "eval" / "run_baseline.py"

_spec = importlib.util.spec_from_file_location("run_baseline_under_test", EVAL_SCRIPT)
run_baseline = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(run_baseline)


def _chunk(gold_parent_id: str, doc_id: int):
    return SimpleNamespace(
        id=gold_parent_id,
        doc_id=doc_id,
        content="正文",
        rrf_channels={},
        rrf_score=0.0,
    )


def _all_chunks(case: dict) -> list:
    return [
        _chunk(gold, concept["doc_ids"][0])
        for concept in case["concepts"]
        for gold in concept["gold_parent_ids"]
    ]


def _case_for_question(question: str) -> dict:
    for case in run_baseline.MULTI_CONCEPT_CASES:
        if case["question"] == question:
            return case
    raise AssertionError(f"未知问题: {question}")


class _FakeRetriever:
    def __init__(self, single_covers_all: bool = False) -> None:
        self.single_covers_all = single_covers_all

    async def retrieve(self, query, k, doc_id=0, **kwargs):
        case = _case_for_question(query)
        chunks = _all_chunks(case)
        if self.single_covers_all:
            return chunks
        return chunks[:1]

    async def retrieve_multi_concept(self, query, k, doc_id=0, **kwargs):
        return _all_chunks(_case_for_question(query))


def _args():
    return SimpleNamespace(
        k=5,
        repeat=1,
        fusion="function",
        recall_k=None,
        recall_k_dense=None,
        recall_k_sparse=None,
        sparse_weight=None,
        rrf_k=None,
    )


def test_cases_split_into_expected_concept_count():
    for case in run_baseline.MULTI_CONCEPT_CASES:
        fragments = run_baseline.split_query_concepts(case["question"])
        assert len(fragments) == len(case["concepts"])


def test_percentile_uses_nearest_rank():
    values = list(range(1, 11))

    assert run_baseline.percentile(values, 0.9) == 9
    assert run_baseline.percentile([], 0.9) is None


def test_concept_eval_reports_coverage_and_p90():
    cases, summary, exit_code = asyncio.run(
        run_baseline.evaluate_concept_cases(
            _FakeRetriever(),
            _args(),
            "function",
            None,
        )
    )

    assert len(cases) == len(run_baseline.MULTI_CONCEPT_CASES)
    assert summary["multi_all_covered"] is True
    assert summary["single_missed_cases"] >= 1
    assert summary["p90_ms"]["single"] is not None
    assert summary["p90_ms"]["multi"] is not None
    assert exit_code == 0


def test_concept_eval_fails_when_single_baseline_covers_all():
    _, summary, exit_code = asyncio.run(
        run_baseline.evaluate_concept_cases(
            _FakeRetriever(single_covers_all=True),
            _args(),
            "function",
            None,
        )
    )

    assert summary["single_missed_cases"] == 0
    assert exit_code == 1


def test_concept_eval_is_opt_in(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_baseline.py"])
    default_args = run_baseline.parse_args()
    assert default_args.concept_eval is False
    assert default_args.concept_output.name == "multi_concept_last_run.json"

    monkeypatch.setattr(sys, "argv", ["run_baseline.py", "--concept-eval"])
    enabled_args = run_baseline.parse_args()
    assert enabled_args.concept_eval is True


def test_transient_retrieval_error_is_retried(monkeypatch):
    monkeypatch.setattr(run_baseline, "RETRIEVAL_RETRY_DELAYS", (0.0, 0.0, 0.0))

    class FlakyRetriever:
        def __init__(self):
            self.calls = 0

        async def retrieve(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError(
                    "MilvusException: code=10001, context deadline exceeded"
                )
            return [_chunk("gold-1", 101)]

    retriever = FlakyRetriever()

    parents, _, _ = asyncio.run(
        run_baseline.retrieve_parents(
            retriever,
            "问题",
            _args(),
            "function",
            None,
        )
    )

    assert len(parents) == 1
    assert retriever.calls == 2


def test_non_transient_retrieval_error_is_not_retried(monkeypatch):
    monkeypatch.setattr(run_baseline, "RETRIEVAL_RETRY_DELAYS", (0.0, 0.0, 0.0))

    class BrokenRetriever:
        def __init__(self):
            self.calls = 0

        async def retrieve(self, *args, **kwargs):
            self.calls += 1
            raise RuntimeError("boom")

    retriever = BrokenRetriever()

    with pytest.raises(RuntimeError):
        asyncio.run(
            run_baseline.retrieve_parents(
                retriever,
                "问题",
                _args(),
                "function",
                None,
            )
        )

    assert retriever.calls == 1
