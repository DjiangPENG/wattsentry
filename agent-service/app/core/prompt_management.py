"""Langfuse Prompt 版本管理。

进程启动时把生产 Prompt 从 Langfuse 的 `production` 标签拉取到不可变快照；
未启用、拉取失败或超时时回退到 `app.agents.prompts` 中的代码默认值。
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Literal

from app.agents.prompts import (
    CATALOG_PROMPT,
    CHITCHAT_PROMPT,
    CONTINUATION_PROMPT,
    INTENT_ROUTER_PROMPT,
    KNOWLEDGE_PROMPT,
    MARKDOWN_OPTIMIZATION_PROMPT,
    SUGGESTION_PROMPT,
    SUMMARY_PROMPT,
    SYSTEM_PROMPT,
    WEB_PROMPT,
    WRITER_PROMPT,
)
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

ADVISOR_SYSTEM_PROMPT = "wattsentry/advisor-system"
SUBAGENT_KNOWLEDGE_PROMPT = "wattsentry/subagent-knowledge"
SUBAGENT_CATALOG_PROMPT = "wattsentry/subagent-catalog"
SUBAGENT_WEB_PROMPT = "wattsentry/subagent-web"
SUBAGENT_WRITER_PROMPT = "wattsentry/subagent-writer"
CONTEXT_SUMMARY_PROMPT = "wattsentry/context-summary"
INTENT_ROUTER_PROMPT_NAME = "wattsentry/intent-router"
CHITCHAT_PROMPT_NAME = "wattsentry/chitchat"
SUGGESTION_PROMPT_NAME = "wattsentry/suggestion"
MARKDOWN_OPTIMIZATION_PROMPT_NAME = "wattsentry/markdown-optimization"
CONTINUATION_PROMPT_NAME = "wattsentry/continuation"

_MUSTACHE_VAR = re.compile(r"{{\s*(\w+)\s*}}")
_TOTAL_FETCH_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class PromptSpec:
    name: str
    default: str
    description: str
    variables: tuple[str, ...] = ()


@dataclass(frozen=True)
class PromptInfo:
    name: str
    text: str
    version: int
    source: Literal["langfuse", "code"]


PROMPT_SPECS: tuple[PromptSpec, ...] = (
    PromptSpec(ADVISOR_SYSTEM_PROMPT, SYSTEM_PROMPT, "主 Agent 系统提示词"),
    PromptSpec(SUBAGENT_KNOWLEDGE_PROMPT, KNOWLEDGE_PROMPT, "库内检索子代理"),
    PromptSpec(SUBAGENT_CATALOG_PROMPT, CATALOG_PROMPT, "候选文档子代理"),
    PromptSpec(SUBAGENT_WEB_PROMPT, WEB_PROMPT, "联网检索子代理"),
    PromptSpec(SUBAGENT_WRITER_PROMPT, WRITER_PROMPT, "方案写作子代理"),
    PromptSpec(
        CONTEXT_SUMMARY_PROMPT,
        SUMMARY_PROMPT.replace("{messages}", "{{messages}}"),
        "上下文压缩摘要",
        variables=("messages",),
    ),
    PromptSpec(INTENT_ROUTER_PROMPT_NAME, INTENT_ROUTER_PROMPT, "意图识别"),
    PromptSpec(CHITCHAT_PROMPT_NAME, CHITCHAT_PROMPT, "闲聊客服"),
    PromptSpec(SUGGESTION_PROMPT_NAME, SUGGESTION_PROMPT, "追问建议"),
    PromptSpec(
        MARKDOWN_OPTIMIZATION_PROMPT_NAME,
        MARKDOWN_OPTIMIZATION_PROMPT,
        "文档入库 Markdown 优化",
    ),
    PromptSpec(CONTINUATION_PROMPT_NAME, CONTINUATION_PROMPT, "停止后续写指令"),
)

_SPECS_BY_NAME = {spec.name: spec for spec in PROMPT_SPECS}
_snapshot: dict[str, PromptInfo] | None = None


def _to_runtime_template(text: str) -> str:
    """把 Langfuse 的 {{var}} 转成运行时的 {var}，不动 JSON 花括号。"""
    return _MUSTACHE_VAR.sub(r"{\1}", text)


def _local_info(spec: PromptSpec) -> PromptInfo:
    return PromptInfo(
        name=spec.name,
        text=_to_runtime_template(spec.default),
        version=0,
        source="code",
    )


async def _load_prompt(client: object, spec: PromptSpec) -> PromptInfo:
    prompt = await asyncio.to_thread(
        client.get_prompt,  # type: ignore[attr-defined]
        spec.name,
        type="text",
        label=settings.langfuse.prompt_label,
        fallback=spec.default,
        max_retries=0,
        fetch_timeout_seconds=settings.langfuse.prompt_fetch_timeout_seconds,
    )
    text = prompt.get_langchain_prompt() if spec.variables else prompt.prompt
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Langfuse 返回了空的 Prompt")

    if getattr(prompt, "is_fallback", False):
        return _local_info(spec)
    return PromptInfo(
        name=spec.name,
        text=text,
        version=int(prompt.version),
        source="langfuse",
    )


async def initialize_prompts() -> None:
    """拉取一次 Prompt 快照；任何失败都不阻断应用启动。"""
    global _snapshot

    from app.core.observability import get_langfuse

    client = get_langfuse()
    if client is None:
        _snapshot = {spec.name: _local_info(spec) for spec in PROMPT_SPECS}
        logger.info("Langfuse Prompt 管理未启用，使用代码默认值", count=len(_snapshot))
        return

    tasks = [_load_prompt(client, spec) for spec in PROMPT_SPECS]
    try:
        results = await asyncio.wait_for(
            asyncio.gather(*tasks, return_exceptions=True),
            timeout=_TOTAL_FETCH_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        _snapshot = {spec.name: _local_info(spec) for spec in PROMPT_SPECS}
        logger.warning("Langfuse Prompt 拉取整体超时，全部使用代码默认值")
        return

    snapshot: dict[str, PromptInfo] = {}
    for spec, result in zip(PROMPT_SPECS, results):
        if isinstance(result, PromptInfo):
            snapshot[spec.name] = result
        else:
            snapshot[spec.name] = _local_info(spec)
            logger.warning(
                "Langfuse Prompt 拉取失败，使用代码默认值",
                prompt_name=spec.name,
                error=str(result),
            )

    _snapshot = snapshot
    for info in snapshot.values():
        logger.info(
            "Prompt 已加载",
            prompt_name=info.name,
            prompt_version=info.version,
            prompt_source=info.source,
        )


def get_prompt_info(name: str) -> PromptInfo:
    if _snapshot is not None and name in _snapshot:
        return _snapshot[name]
    return _local_info(_SPECS_BY_NAME[name])


def get_prompt_text(name: str) -> str:
    return get_prompt_info(name).text


def prompt_versions() -> dict[str, int]:
    return {spec.name: get_prompt_info(spec.name).version for spec in PROMPT_SPECS}


def prompt_model_metadata(name: str) -> dict[str, str | int]:
    info = get_prompt_info(name)
    return {
        "prompt_name": info.name,
        "prompt_version": info.version,
        "prompt_source": info.source,
    }


def _reset_prompts() -> None:
    global _snapshot
    _snapshot = None


__all__ = [
    "ADVISOR_SYSTEM_PROMPT",
    "CHITCHAT_PROMPT_NAME",
    "CONTEXT_SUMMARY_PROMPT",
    "CONTINUATION_PROMPT_NAME",
    "INTENT_ROUTER_PROMPT_NAME",
    "MARKDOWN_OPTIMIZATION_PROMPT_NAME",
    "PROMPT_SPECS",
    "PromptInfo",
    "PromptSpec",
    "SUBAGENT_CATALOG_PROMPT",
    "SUBAGENT_KNOWLEDGE_PROMPT",
    "SUBAGENT_WEB_PROMPT",
    "SUBAGENT_WRITER_PROMPT",
    "SUGGESTION_PROMPT_NAME",
    "_reset_prompts",
    "get_prompt_info",
    "get_prompt_text",
    "initialize_prompts",
    "prompt_model_metadata",
    "prompt_versions",
]
