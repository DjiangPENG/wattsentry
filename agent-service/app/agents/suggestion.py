import asyncio
import re
from threading import Lock
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core.config import settings
from app.core.logging import get_logger
from app.core.prompt_management import (
    SUGGESTION_PROMPT_NAME,
    get_prompt_text,
    prompt_model_metadata,
)

logger = get_logger(__name__)

MAX_MESSAGES = 6
MAX_MESSAGE_CHARS = 300
MAX_SUGGESTION_CHARS = 50
GENERATION_TIMEOUT_SECONDS = 8

_QUOTE_CHARS = "\"'“”‘’「」『』"
_MARKDOWN_PATTERN = re.compile(r"[*_`#>\[\]]")


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return " ".join(parts)
    return ""


def build_context(messages: list[Any]) -> str | None:
    """提取最近几条纯文本问答；不足一问一答时返回 None。"""
    selected: list[str] = []
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            role = "用户"
        elif isinstance(message, AIMessage) and not message.tool_calls:
            role = "助手"
        else:
            continue
        text = " ".join(_text_of(message.content).split())
        if not text:
            continue
        selected.append(f"{role}：{text[:MAX_MESSAGE_CHARS]}")
        if len(selected) >= MAX_MESSAGES:
            break
    if len(selected) < 2:
        return None
    return "\n".join(reversed(selected))


def clean_suggestion(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip().strip(_QUOTE_CHARS)
    text = _MARKDOWN_PATTERN.sub("", text)
    text = " ".join(text.split())
    if not text:
        return None
    return text[:MAX_SUGGESTION_CHARS]


class PromptSuggester:
    def __init__(self) -> None:
        self.model = init_chat_model(
            settings.llm.chat_model,
            api_key=settings.llm.api_key,
            extra_body={"thinking": {"type": "disabled"}},
            max_tokens=64,
            metadata=prompt_model_metadata(SUGGESTION_PROMPT_NAME),
        )

    async def agenerate(
        self,
        context: str,
        config: dict[str, Any] | None = None,
    ) -> str | None:
        response = await self.model.ainvoke(
            [
                SystemMessage(content=get_prompt_text(SUGGESTION_PROMPT_NAME)),
                HumanMessage(content=f"最近对话：\n{context}\n\n请生成下一句追问建议。"),
            ],
            config=config,
        )
        return clean_suggestion(getattr(response, "content", response))


_suggester: PromptSuggester | None = None
_suggester_lock = Lock()


def get_suggester() -> PromptSuggester:
    global _suggester
    if _suggester is None:
        with _suggester_lock:
            if _suggester is None:
                _suggester = PromptSuggester()
    return _suggester


async def generate_suggestion(
    messages: list[Any],
    *,
    config: dict[str, Any] | None = None,
) -> str | None:
    context = build_context(messages)
    if context is None:
        return None
    try:
        suggester = get_suggester()
        awaitable = (
            suggester.agenerate(context, config=config)
            if config
            else suggester.agenerate(context)
        )
        raw = await asyncio.wait_for(
            awaitable,
            timeout=GENERATION_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        logger.warning("生成对话建议超时")
        return None
    except Exception:
        logger.exception("生成对话建议失败")
        return None
    suggestion = clean_suggestion(raw)
    if suggestion:
        logger.info(f"生成对话建议完成, chars={len(suggestion)}")
    return suggestion
