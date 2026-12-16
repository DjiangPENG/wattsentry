"""WattSentry 回答质量评测 CLI（Langfuse + Ragas + DeepEval）。

用法（在 agent-service 下，使用独立 Python 3.12 评测环境）：
    .venv-eval/bin/python -X utf8 -m eval.run_qa_eval --mode collect --username ... --password ...
    .venv-eval/bin/python -X utf8 -m eval.run_qa_eval --mode ragas
    .venv-eval/bin/python -X utf8 -m eval.run_qa_eval --mode deepeval
    .venv-eval/bin/python -X utf8 -m eval.run_qa_eval --mode all
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from eval.langfuse_eval.collector import CollectError, run_collect  # noqa: E402
from eval.langfuse_eval.constants import (  # noqa: E402
    ALL_MODES,
    DEFAULT_BAD_CASE_THRESHOLD,
    DEFAULT_COLLECTED_FILE,
    DEFAULT_DATASET,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SEED,
)
from eval.langfuse_eval.runner import run_eval  # noqa: E402
from eval.langfuse_eval.task import CollectedFileError  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="WattSentry 回答质量评测")
    parser.add_argument(
        "--mode",
        required=True,
        choices=ALL_MODES,
        help="collect：采集回答；ragas/deepeval/all：运行评测",
    )
    parser.add_argument("--run-name", default=None)
    parser.add_argument(
        "--collected-file",
        type=Path,
        default=DEFAULT_COLLECTED_FILE,
    )
    parser.add_argument(
        "--bad-case-threshold",
        type=float,
        default=DEFAULT_BAD_CASE_THRESHOLD,
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--seed", type=Path, default=DEFAULT_SEED)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--base-url", default="http://127.0.0.1:8300")
    parser.add_argument("--username", default=None)
    parser.add_argument("--password", default=None)
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit 必须 >= 1")
    if not 0.0 <= args.bad_case_threshold <= 1.0:
        parser.error("--bad-case-threshold 必须在 0 到 1 之间")
    if args.timeout <= 0:
        parser.error("--timeout 必须 > 0")
    return args


def require_langfuse_client() -> Any:
    from app.core import observability
    from app.core.config import settings

    if not settings.langfuse.enabled:
        raise RuntimeError(
            "Langfuse 未启用或缺少密钥：请在 agent-service/.env 设置 "
            "LANGFUSE_TRACING_ENABLED=true 以及 LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY"
        )
    client = observability.get_langfuse()
    if client is None:
        raise RuntimeError("Langfuse 客户端初始化失败，请检查密钥与 LANGFUSE_BASE_URL")
    return client


def _print_collect_row(row: dict[str, Any]) -> None:
    print(
        f"[collect] {row.get('id')} status={row.get('status')} "
        f"contexts={len(row.get('contexts') or [])}"
    )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.mode == "collect":
            client = require_langfuse_client()
            password = args.password or os.getenv("WATTSENTRY_PASSWORD")
            rows = run_collect(
                client,
                dataset_name=args.dataset,
                seed_path=args.seed,
                collected_file=args.collected_file,
                base_url=args.base_url,
                username=args.username,
                password=password,
                timeout=args.timeout,
                limit=args.limit,
                on_row=_print_collect_row,
            )
            ok_count = sum(1 for row in rows if row.get("status") == "ok")
            print(f"采集完成：{len(rows)} 条，ok={ok_count}，写入 {args.collected_file}")
            return 0
        summary = run_eval(
            mode=args.mode,
            run_name=args.run_name,
            collected_file=args.collected_file,
            threshold=args.bad_case_threshold,
            limit=args.limit,
            dataset_name=args.dataset,
            seed_path=args.seed,
            output_dir=args.output_dir,
        )
        print(
            f"评测完成：mode={summary['mode']} run_name={summary['run_name']} "
            f"items={len(summary['records'])} bad_cases={len(summary['bad_cases'])}"
        )
        print(f"产物目录：{Path(args.output_dir).as_posix()}")
        return 0
    except (CollectedFileError, CollectError) as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI 统一失败出口
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    finally:
        from app.core.observability import shutdown_langfuse

        shutdown_langfuse()


if __name__ == "__main__":
    raise SystemExit(main())
