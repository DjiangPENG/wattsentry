from __future__ import annotations

import copy
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from eval.langfuse_eval.artifacts import (
    build_item_records,
    collect_bad_cases,
    write_bad_cases_csv,
    write_deepeval_json,
    write_ragas_csv,
    write_report,
)
from eval.langfuse_eval.common import FailureRecorder
from eval.langfuse_eval.constants import (
    ARTIFACT_FILES,
    DEFAULT_BAD_CASE_THRESHOLD,
    DEFAULT_COLLECTED_FILE,
    DEFAULT_DATASET,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SEED,
    EVAL_MODES,
    PROJECT_ROOT,
)
from eval.langfuse_eval.deepeval_eval import build_deepeval_evaluators
from eval.langfuse_eval.ragas_eval import build_ragas_evaluators
from eval.langfuse_eval.task import build_task, load_collected_rows


def default_run_name(mode: str, now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    stamp = moment.astimezone(timezone.utc).strftime("%Y%m%d-%H%M%S")
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=PROJECT_ROOT,
            text=True,
        ).strip()
    except Exception:  # noqa: BLE001 - 无 git 时用时间戳
        sha = "nogit"
    return f"qa-eval-{mode}-{sha}-{stamp}"


def _default_ragas_builder(
    settings_obj: Any, failure_recorder: FailureRecorder
) -> tuple[list[Any], list[str]]:
    return build_ragas_evaluators(
        judge_model=settings_obj.eval.judge_model,
        deepseek_api_key=settings_obj.llm.api_key,
        deepseek_base_url=settings_obj.eval.deepseek_base_url,
        dashscope_api_key=settings_obj.rag.dashscope_api_key,
        dashscope_embed_model=settings_obj.eval.dashscope_embed_model,
        dashscope_base_url=settings_obj.eval.dashscope_base_url,
        failure_recorder=failure_recorder,
    )


def _default_deepeval_builder(
    settings_obj: Any, failure_recorder: FailureRecorder, threshold: float
) -> tuple[list[Any], list[str]]:
    return build_deepeval_evaluators(
        judge_model=settings_obj.eval.judge_model,
        deepseek_api_key=settings_obj.llm.api_key,
        deepseek_base_url=settings_obj.eval.deepseek_base_url,
        threshold=threshold,
        failure_recorder=failure_recorder,
    )


def _limited_dataset(dataset: Any, limit: int | None) -> Any:
    if limit is None:
        return dataset
    clone = copy.copy(dataset)
    clone.items = list(dataset.items)[: max(0, limit)]
    return clone


def run_eval(
    *,
    mode: str,
    run_name: str | None = None,
    collected_file: Path = DEFAULT_COLLECTED_FILE,
    threshold: float = DEFAULT_BAD_CASE_THRESHOLD,
    limit: int | None = None,
    dataset_name: str = DEFAULT_DATASET,
    seed_path: Path = DEFAULT_SEED,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    client: Any = None,
    settings_obj: Any = None,
    ragas_builder: Callable[..., tuple[list[Any], list[str]]] | None = None,
    deepeval_builder: Callable[..., tuple[list[Any], list[str]]] | None = None,
    generator_model: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    if mode not in EVAL_MODES:
        raise ValueError(f"不支持的评测 mode：{mode}；允许值：{', '.join(EVAL_MODES)}")
    if settings_obj is None:
        from app.core.config import settings as settings_obj  # noqa: PLC0414
    rows = load_collected_rows(Path(collected_file))
    resolved_run_name = run_name or default_run_name(mode, now=now)

    if client is None:
        from app.core.observability import get_langfuse

        client = get_langfuse()
    if client is None:
        raise RuntimeError(
            "Langfuse 未启用或缺少密钥：请检查 LANGFUSE_TRACING_ENABLED、"
            "LANGFUSE_PUBLIC_KEY 与 LANGFUSE_SECRET_KEY"
        )

    failure_recorder = FailureRecorder()
    evaluators: list[Any] = []
    active_metrics: list[str] = []
    if mode in ("ragas", "all"):
        builder = ragas_builder or _default_ragas_builder
        ragas_evaluators, ragas_names = builder(settings_obj, failure_recorder)
        evaluators.extend(ragas_evaluators)
        active_metrics.extend(ragas_names)
    if mode in ("deepeval", "all"):
        builder = deepeval_builder or _default_deepeval_builder
        deepeval_evaluators, deepeval_names = builder(
            settings_obj, failure_recorder, threshold
        )
        evaluators.extend(deepeval_evaluators)
        active_metrics.extend(deepeval_names)

    dataset = _limited_dataset(client.get_dataset(dataset_name), limit)
    task = build_task(rows)
    experiment_metadata = {
        "trigger": "cli",
        "mode": mode,
        "run_name": resolved_run_name,
        "collected_file": Path(collected_file).as_posix(),
        "bad_case_threshold": float(threshold),
        "judge_model": settings_obj.eval.judge_model,
    }
    try:
        result = dataset.run_experiment(
            name=f"qa-eval-{mode}",
            run_name=resolved_run_name,
            task=task,
            evaluators=evaluators,
            max_concurrency=1,
            metadata=experiment_metadata,
        )
    finally:
        flush = getattr(client, "flush", None)
        if callable(flush):
            flush()

    records = build_item_records(result)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    ragas_path = output / ARTIFACT_FILES["ragas_csv"]
    deepeval_path = output / ARTIFACT_FILES["deepeval_json"]
    bad_cases_path = output / ARTIFACT_FILES["bad_cases_csv"]
    report_path = output / ARTIFACT_FILES["report_md"]

    write_ragas_csv(records, ragas_path)
    write_deepeval_json(records, deepeval_path, failure_recorder)
    bad_cases = collect_bad_cases(
        records,
        threshold=threshold,
        active_metrics=active_metrics,
        failures=failure_recorder,
    )
    write_bad_cases_csv(bad_cases, bad_cases_path)
    write_report(
        records,
        bad_cases=bad_cases,
        mode=mode,
        run_name=resolved_run_name,
        threshold=threshold,
        judge_model=settings_obj.eval.judge_model,
        generator_model=generator_model or settings_obj.llm.chat_model,
        dataset_name=dataset_name,
        seed_path=seed_path,
        collected_file=collected_file,
        active_metrics=active_metrics,
        output_path=report_path,
    )

    return {
        "mode": mode,
        "run_name": resolved_run_name,
        "result": result,
        "records": records,
        "bad_cases": bad_cases,
        "active_metrics": active_metrics,
        "artifacts": {
            "ragas_csv": ragas_path,
            "deepeval_json": deepeval_path,
            "bad_cases_csv": bad_cases_path,
            "report_md": report_path,
        },
    }
