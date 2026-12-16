from __future__ import annotations

import math
from typing import Any

from langfuse import Evaluation

from eval.langfuse_eval.common import (
    FailureRecorder,
    output_item_id,
    output_question,
)
from eval.langfuse_eval.constants import DEEPEVAL_METRIC_KEYS
from eval.langfuse_eval.task import is_scorable_output


def _load_factories() -> dict[str, Any]:
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric
    from deepeval.models import OpenAIModel
    from deepeval.test_case import LLMTestCase

    return {
        "OpenAIModel": OpenAIModel,
        "LLMTestCase": LLMTestCase,
        "AnswerRelevancyMetric": AnswerRelevancyMetric,
        "FaithfulnessMetric": FaithfulnessMetric,
    }


def create_deepeval_metrics(
    *,
    judge_model: str,
    deepseek_api_key: str,
    deepseek_base_url: str,
    threshold: float,
    factories: dict[str, Any] | None = None,
) -> dict[str, Any]:
    f = factories or _load_factories()
    judge = f["OpenAIModel"](
        model=judge_model,
        api_key=deepseek_api_key,
        base_url=deepseek_base_url,
        temperature=0,
    )
    return {
        "answer_relevancy": f["AnswerRelevancyMetric"](
            threshold=threshold,
            model=judge,
            include_reason=True,
        ),
        "faithfulness": f["FaithfulnessMetric"](
            threshold=threshold,
            model=judge,
            include_reason=True,
        ),
    }


def _default_case_factory(**kwargs: Any) -> Any:
    from deepeval.test_case import LLMTestCase

    return LLMTestCase(**kwargs)


def make_deepeval_evaluator(
    metric_key: str,
    metric: Any,
    judge_model: str,
    threshold: float,
    failure_recorder: FailureRecorder,
    *,
    case_factory: Any = None,
):
    evaluation_name = f"deepeval.{metric_key}"
    build_case = case_factory or _default_case_factory

    async def evaluator(
        *,
        input: Any = None,
        output: Any = None,
        expected_output: Any = None,
        metadata: Any = None,
        **_: Any,
    ) -> Evaluation | None:
        if not is_scorable_output(output):
            return None
        item_id = output_item_id(output, input)
        question = output_question(output, input)
        answer = str(output.get("answer") or "")
        contexts = [str(context) for context in output.get("contexts") or []]
        reference = str(output.get("reference") or "")
        try:
            case = build_case(
                input=question,
                actual_output=answer,
                retrieval_context=contexts,
                expected_output=reference,
            )
            await metric.a_measure(case)
            score = getattr(metric, "score", None)
            if score is None:
                raise ValueError(f"{evaluation_name} 返回 None")
            value = float(score)
            if math.isnan(value):
                raise ValueError(f"{evaluation_name} 返回 NaN")
            reason = getattr(metric, "reason", None)
            return Evaluation(
                name=evaluation_name,
                value=value,
                comment=str(reason) if reason is not None else "",
                metadata={"framework": "deepeval", "judge_model": judge_model},
            )
        except Exception as exc:  # noqa: BLE001 - 指标失败返回 None 并记录原因
            failure_recorder.record(item_id, evaluation_name, str(exc))
            return None

    evaluator.__name__ = f"deepeval_{metric_key}_evaluator"
    return evaluator


def build_deepeval_evaluators(
    *,
    judge_model: str,
    deepseek_api_key: str,
    deepseek_base_url: str,
    threshold: float,
    failure_recorder: FailureRecorder,
    metrics: dict[str, Any] | None = None,
    factories: dict[str, Any] | None = None,
    case_factory: Any = None,
) -> tuple[list[Any], list[str]]:
    if metrics is None:
        metrics = create_deepeval_metrics(
            judge_model=judge_model,
            deepseek_api_key=deepseek_api_key,
            deepseek_base_url=deepseek_base_url,
            threshold=threshold,
            factories=factories,
        )
    ordered_keys = [key for key in DEEPEVAL_METRIC_KEYS if key in metrics]
    evaluators = [
        make_deepeval_evaluator(
            key,
            metrics[key],
            judge_model,
            threshold,
            failure_recorder,
            case_factory=case_factory,
        )
        for key in ordered_keys
    ]
    active_names = [f"deepeval.{key}" for key in ordered_keys]
    return evaluators, active_names
