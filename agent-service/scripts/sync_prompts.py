"""把代码里的默认 Prompt 同步到 Langfuse。

用法（agent-service 目录）：
    .venv/bin/python -X utf8 scripts/sync_prompts.py --dry-run
    .venv/bin/python -X utf8 scripts/sync_prompts.py                 # 只补齐缺失的 Prompt
    .venv/bin/python -X utf8 scripts/sync_prompts.py --update        # 内容不同时创建新版本
    .venv/bin/python -X utf8 scripts/sync_prompts.py --update --promote
    .venv/bin/python -X utf8 scripts/sync_prompts.py --check         # 只检查漂移，不写入
"""

import argparse
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import settings
from app.core.observability import get_langfuse, shutdown_langfuse
from app.core.prompt_management import PROMPT_SPECS, PromptSpec


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="同步代码默认 Prompt 到 Langfuse")
    parser.add_argument("--update", action="store_true", help="内容不同时创建新版本")
    parser.add_argument(
        "--promote",
        action="store_true",
        help="配合 --update，把新版本标记为 production",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只比对 Langfuse 最新版本与代码默认值，输出漂移清单",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将要执行的动作，不写入 Langfuse",
    )
    return parser.parse_args()


def list_prompt_versions(client) -> dict[str, list[int]]:
    versions: dict[str, list[int]] = {}
    page = 1
    while True:
        response = client.api.prompts.list(page=page, limit=100)
        for item in response.data:
            versions[item.name] = list(item.versions)
        if page >= response.meta.total_pages:
            return versions
        page += 1


def latest_prompt(client, spec: PromptSpec, version: int) -> Any:
    return client.get_prompt(
        spec.name,
        version=version,
        type="text",
        max_retries=0,
        fetch_timeout_seconds=settings.langfuse.prompt_fetch_timeout_seconds,
    )


def create_prompt(client, spec: PromptSpec, promote: bool) -> None:
    client.create_prompt(
        name=spec.name,
        prompt=spec.default,
        type="text",
        labels=["production"] if promote else [],
        commit_message="sync from code defaults",
    )


def main() -> int:
    args = parse_args()
    if args.promote and not args.update:
        print("--promote 需要配合 --update 使用")
        return 2
    if not settings.langfuse.enabled:
        print("Langfuse 未启用：请检查 LANGFUSE_TRACING_ENABLED 与密钥配置")
        return 2

    client = get_langfuse()
    if client is None:
        print("无法初始化 Langfuse 客户端")
        return 2

    created = updated = skipped = drift = 0
    try:
        existing = list_prompt_versions(client)
        for spec in PROMPT_SPECS:
            versions = existing.get(spec.name)
            if not versions:
                if args.check:
                    drift += 1
                    print(f"[missing] {spec.name} (Langfuse 中不存在)")
                    continue
                created += 1
                print(f"[create] {spec.name} -> v1 production")
                if not args.dry_run:
                    create_prompt(client, spec, promote=True)
                continue

            current = latest_prompt(client, spec, max(versions))
            current_text = current.prompt
            if current_text == spec.default:
                skipped += 1
                print(f"[skip]   {spec.name} (v{current.version} 已一致)")
                continue

            drift += 1
            if args.check:
                print(f"[drift]  {spec.name} (Langfuse v{current.version} 与代码默认值不同)")
                continue
            if not args.update:
                print(
                    f"[drift]  {spec.name} (v{current.version} 与代码默认值不同；"
                    "使用 --update 创建新版本)"
                )
                continue

            updated += 1
            labels = " production" if args.promote else ""
            print(f"[update] {spec.name} -> 新版本{labels}")
            if not args.dry_run:
                create_prompt(client, spec, promote=args.promote)
    finally:
        shutdown_langfuse()

    print(
        f"\n完成：新建 {created}，更新 {updated}，跳过 {skipped}，漂移 {drift}"
        + ("（dry-run，未写入）" if args.dry_run else "")
    )
    if args.check and drift:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
