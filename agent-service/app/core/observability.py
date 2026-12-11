from __future__ import annotations

from threading import Lock
from typing import Any

from app.core.config import settings
from app.core.logging import get_logger
from app.core.prompt_management import prompt_versions

logger = get_logger(__name__)

_client: Any | None = None
_client_lock = Lock()


def is_enabled() -> bool:
    return settings.langfuse.enabled


def get_langfuse() -> Any | None:
    """懒加载 Langfuse 客户端；未启用或缺少密钥时返回 None。"""
    global _client
    if not is_enabled():
        return None

    if _client is None:
        with _client_lock:
            if _client is None:
                from langfuse import Langfuse

                _client = Langfuse(
                    public_key=settings.langfuse.public_key,
                    secret_key=settings.langfuse.secret_key,
                    base_url=settings.langfuse.base_url,
                    environment=settings.langfuse.environment,
                    sample_rate=settings.langfuse.sample_rate,
                    tracing_enabled=True,
                )
                logger.info(
                    "Langfuse 追踪已启用",
                    base_url=settings.langfuse.base_url,
                    environment=settings.langfuse.environment,
                    sample_rate=settings.langfuse.sample_rate,
                )
    return _client


def get_callback_handler() -> Any | None:
    """为单次调用创建独立的 CallbackHandler，避免并发请求共享运行状态。"""
    if get_langfuse() is None:
        return None

    from langfuse.langchain import CallbackHandler

    return CallbackHandler()


def trace_config(
    config: dict[str, Any] | None = None,
    *,
    user_id: int | str | None = None,
    thread_id: str | None = None,
    trace_name: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """把 Langfuse 回调与 trace 维度合并进 LangChain/LangGraph config。"""
    merged_config = dict(config or {})
    handler = get_callback_handler()
    if handler is None:
        return merged_config

    callbacks = list(merged_config.get("callbacks") or [])
    callbacks.append(handler)
    merged_config["callbacks"] = callbacks

    merged_metadata = dict(merged_config.get("metadata") or {})
    merged_metadata.update(metadata or {})
    merged_metadata.setdefault("prompt_versions", prompt_versions())
    if user_id is not None:
        merged_metadata["langfuse_user_id"] = str(user_id)
    if thread_id is not None:
        merged_metadata["langfuse_session_id"] = str(thread_id)
    if trace_name:
        merged_metadata["langfuse_trace_name"] = trace_name
    if tags:
        merged_metadata["langfuse_tags"] = list(tags)
    merged_config["metadata"] = merged_metadata
    return merged_config


def shutdown_langfuse() -> None:
    """进程退出前把缓冲区中的 trace 全部发送出去。"""
    global _client
    if _client is None:
        return

    try:
        _client.flush()
        _client.shutdown()
        logger.info("Langfuse 追踪已刷新并关闭")
    except Exception:
        logger.exception("关闭 Langfuse 失败")
    finally:
        _client = None
