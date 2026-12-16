from __future__ import annotations

import math
from typing import Any

from langfuse import Evaluation

from eval.langfuse_eval.common import (
    FailureRecorder,
    output_item_id,
    output_question,
)
from eval.langfuse_eval.constants import RAGAS_METRIC_KEYS
from eval.langfuse_eval.task import is_scorable_output


def ragas_metric_keys(dashscope_api_key: str | None) -> tuple[str, ...]:
    keys = ["faithfulness", "context_precision", "context_recall"]
    if dashscope_api_key and dashscope_api_key.strip():
        keys.append("answer_relevancy")
    return tuple(keys)


def _load_factories() -> dict[str, Any]:
    from openai import AsyncOpenAI
    from ragas.embeddings.base import embedding_factory
    from ragas.llms import llm_factory
    from ragas.metrics.collections import (
        AnswerRelevancy,
        ContextPrecision,
        ContextRecall,
        Faithfulness,
    )

    return {
        "async_openai": AsyncOpenAI,
        "llm_factory": llm_factory,
        "embedding_factory": embedding_factory,
        "Faithfulness": Faithfulness,
        "ContextPrecision": ContextPrecision,
        "ContextRecall": ContextRecall,
        "AnswerRelevancy": AnswerRelevancy,
    }


def create_ragas_metrics(
    *,
    judge_model: str,
    deepseek_api_key: str,
    deepseek_base_url: str,
    dashscope_api_key: str | None,
    dashscope_embed_model: str,
    dashscope_base_url: str,
    factories: dict[str, Any] | None = None,
) -> dict[str, Any]:
    f = factories or _load_factories()
    judge_client = f["async_openai"](
        api_key=deepseek_api_key,
        base_url=deepseek_base_url,
        timeout=180,
        max_retries=3,
    )
    llm = f["llm_factory"](
        judge_model,
        provider="openai",
        client=judge_client,
        max_tokens=16384,
    )
    metrics: dict[str, Any] = {
        "faithfulness": f["Faithfulness"](llm=llm),
        "context_precision": f["ContextPrecision"](llm=llm),
        "context_recall": f["ContextRecall"](llm=llm),
    }
    if "answer_relevancy" in ragas_metric_keys(dashscope_api_key):
        embed_client = f["async_openai"](
            api_key=dashscope_api_key,
            base_url=dashscope_base_url,
        )
        embeddings = f["embedding_factory"](
            provider="openai",
            model=dashscope_embed_model,
            client=embed_client,
        )
        metrics["answer_relevancy"] = f["AnswerRelevancy"](llm=llm, embeddings=embeddings)
    return metrics


def make_ragas_evaluator(
    metric_key: str,
    metric: Any,
    judge_model: str,
    failure_recorder: FailureRecorder,
):
    metric_name = getattr(metric, "name", None) or metric_key
    evaluation_name = f"ragas.{metric_name}"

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
        if metric_key in ("context_precision", "context_recall") and not reference.strip():
            failure_recorder.record(
                item_id, evaluation_name, f"reference 为空，跳过 {evaluation_name}"
            )
            return None
        try:
            if metric_key == "faithfulness":
                result = await metric.ascore(
                    user_input=question,
                    response=answer,
                    retrieved_contexts=contexts,
                )
            elif metric_key == "context_precision":
                result = await metric.ascore(
                    user_input=question,
                    reference=reference,
                    retrieved_contexts=contexts,
                )
            elif metric_key == "context_recall":
                result = await metric.ascore(
                    user_input=question,
                    retrieved_contexts=contexts,
                    reference=reference,
                )
            elif metric_key == "answer_relevancy":
                result = await metric.ascore(user_input=question, response=answer)
            else:
                raise ValueError(f"未知 Ragas 指标：{metric_key}")
            raw_value = getattr(result, "value", result)
            if raw_value is None:
                raise ValueError(f"{evaluation_name} 返回 None")
            value = float(raw_value)
            if math.isnan(value):
                raise ValueError(f"{evaluation_name} 返回 NaN")
            reason = getattr(result, "reason", None)
            return Evaluation(
                name=evaluation_name,
                value=value,
                comment=str(reason) if reason is not None else "",
                metadata={"framework": "ragas", "judge_model": judge_model},
            )
        except Exception as exc:  # noqa: BLE001 - 指标失败返回 None 并记录原因
            failure_recorder.record(item_id, evaluation_name, str(exc))
            return None

    evaluator.__name__ = f"ragas_{metric_key}_evaluator"
    return evaluator


def build_ragas_evaluators(
    *,
    judge_model: str,
    deepseek_api_key: str,
    deepseek_base_url: str,
    dashscope_api_key: str | None,
    dashscope_embed_model: str,
    dashscope_base_url: str,
    failure_recorder: FailureRecorder,
    metrics: dict[str, Any] | None = None,
    factories: dict[str, Any] | None = None,
) -> tuple[list[Any], list[str]]:
    if metrics is None:
        metrics = create_ragas_metrics(
            judge_model=judge_model,
            deepseek_api_key=deepseek_api_key,
            deepseek_base_url=deepseek_base_url,
            dashscope_api_key=dashscope_api_key,
            dashscope_embed_model=dashscope_embed_model,
            dashscope_base_url=dashscope_base_url,
            factories=factories,
        )
    ordered_keys = [key for key in RAGAS_METRIC_KEYS if key in metrics]
    evaluators = [
        make_ragas_evaluator(key, metrics[key], judge_model, failure_recorder)
        for key in ordered_keys
    ]
    active_names = [
        f"ragas.{getattr(metrics[key], 'name', None) or key}" for key in ordered_keys
    ]
    return evaluators, active_names
