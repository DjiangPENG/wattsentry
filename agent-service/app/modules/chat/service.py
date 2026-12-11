import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from aiostream import stream as astream
from fastapi.encoders import jsonable_encoder
from fastapi.sse import ServerSentEvent
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.stream import CustomTransformer
from langgraph.types import Command
from openai import APITimeoutError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.prompts import CONTINUATION_PROMPT
from app.agents.suggestion import generate_suggestion
from app.core.config import settings
from app.core.exceptions import ApplicationError, error_envelope
from app.core.logging import get_logger
from app.core.observability import trace_config
from app.core.prompt_management import CONTINUATION_PROMPT_NAME, get_prompt_text
from app.modules.chat.exceptions import (
    InterruptConsumedError,
    SuggestionThreadNotFoundError,
)
from app.modules.chat.schemas import ChatRequest
from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from app.modules.chat_thread.repository import ChatThreadRepository
from app.agents.schemas import AgentContext, TraceStep

logger = get_logger(__name__)

# 流里发生异常时给前端的兜底文案
STREAM_ERROR_MESSAGE = "抱歉，助手暂时无法回复，请稍后重试。"
LLM_TIMEOUT_MESSAGE = "模型响应超时，请稍后重试。"
RETRIEVAL_TOOL_NAME = "retrieve_document_chunks"

_ERROR_HINTS = ("失败", "超时", "不可用", "错误")
_MAX_TRACE_OUTPUT = 12000


def _collect_pending_interrupts(snapshot: Any) -> dict[str, Any]:
    """汇总快照与各任务里的待恢复中断，按 id 去重。"""
    pending: dict[str, Any] = {}
    for item in getattr(snapshot, "interrupts", None) or []:
        pending[item.id] = item.value
    for task in getattr(snapshot, "tasks", None) or []:
        for item in getattr(task, "interrupts", None) or []:
            pending.setdefault(item.id, item.value)
    return pending


def _build_resume(
    decision: dict[str, Any],
    pending: dict[str, Any],
) -> dict[str, Any]:
    """把前端提交的恢复映射转成 Command(resume=...)，并给 plan 中断注入幂等 id。"""
    resume: dict[str, Any] = {}
    for interrupt_id, value in decision.items():
        pending_value = pending.get(interrupt_id)
        if (
            isinstance(pending_value, dict)
            and pending_value.get("kind") == "plan"
            and isinstance(value, dict)
        ):
            value = {**value, "_interrupt_id": interrupt_id}
        resume[interrupt_id] = value
    return resume


@dataclass
class ChatPreflight:
    """流开始前完成的校验结果；数据库连接此时已经归还。"""

    config: dict[str, Any]
    resume: dict[str, Any] | None
    snapshot: Any
    pending_interrupts: dict[str, Any]

    @property
    def has_pending_interrupt(self) -> bool:
        return bool(self.pending_interrupts)

# 工具函数名只在后端内部使用，前端展示统一的用户可读名称
TOOL_LABELS = {
    "retrieve_document_chunks": "检索知识库",
    "query_candidate_documents": "查询候选文档",
    "save_ops_plan": "保存处置方案",
}


def _normalize_tool_output(output: Any) -> Any:
    """把工具回调里的输出还原成可解析的 Python 对象。"""
    if isinstance(output, ToolMessage):
        return output.content
    if (
        isinstance(output, dict)
        and output.get("type") == "constructor"
        and isinstance(output.get("id"), list)
        and output["id"]
        and output["id"][-1] == "ToolMessage"
    ):
        kwargs = output.get("kwargs")
        if isinstance(kwargs, dict):
            return kwargs.get("content")
    return output


def _truncate(value: str, limit: int = 120) -> str:
    text = " ".join(value.split())
    return text if len(text) <= limit else f"{text[:limit]}…"


def _content_chars(content: Any) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        total = 0
        for block in content:
            if isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    total += len(text)
            elif isinstance(block, str):
                total += len(block)
        return total
    return 0


def _estimate_prompt_tokens(request: ChatRequest) -> int:
    if request.message:
        return max(1, len(request.message))
    if request.decision is not None:
        return max(
            1,
            len(json.dumps(request.decision, ensure_ascii=False)),
        )
    return 0


def _build_usage(
    request: ChatRequest,
    *,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    usage_found: bool,
    streamed_chars: int,
    full_chars: int,
) -> dict[str, Any]:
    estimated = not usage_found or total_tokens <= 0
    if estimated:
        prompt = _estimate_prompt_tokens(request)
        completion = max(streamed_chars, full_chars)
        return {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
            "estimated": True,
        }

    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens or (prompt_tokens + completion_tokens),
        "estimated": False,
    }


def _render_tool_data(data: Any) -> str:
    """把结构化工具返回渲染成便于阅读的文本。"""
    if isinstance(data, dict):
        items = list(data.items())
        if items and all(
            isinstance(value, dict) and "doc_id" in value for _, value in items
        ):
            blocks = []
            for ref_id, item in items:
                path = " / ".join(item.get("section_path") or [])
                header = f"[{ref_id}] 文档 {item.get('doc_id')} · {item.get('doc_name') or ''}"
                if path:
                    header += f" · {path}"
                blocks.append(f"{header}\n{item.get('content') or ''}")
            return "\n\n".join(blocks)

    if isinstance(data, list) and all(
        isinstance(item, dict) and "id" in item for item in data
    ):
        return "\n".join(
            f"[{item.get('id')}] {item.get('name') or ''}（{item.get('doc_type') or ''}）"
            for item in data
        )

    try:
        return json.dumps(jsonable_encoder(data), ensure_ascii=False, indent=2)
    except (TypeError, ValueError):
        return str(data)


def _format_tool_output(output: Any) -> tuple[str, bool]:
    """把工具返回整理成可展示文本，并限制单步体积。"""
    data = _normalize_tool_output(output)
    if isinstance(data, str):
        try:
            parsed = json.loads(data)
        except (TypeError, ValueError):
            text = data
        else:
            text = _render_tool_data(parsed)
    else:
        text = _render_tool_data(data)
    if len(text) > _MAX_TRACE_OUTPUT:
        return text[:_MAX_TRACE_OUTPUT], True
    return text, False


def _merge_new_sources(
    merged_sources: dict[str, dict[str, Any]],
    incoming: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """把一次检索的新来源并入总集合，并按到达顺序分配展示编号。"""
    new_sources: dict[str, dict[str, Any]] = {}
    for ref_id, item in incoming.items():
        if ref_id in merged_sources or not isinstance(item, dict):
            continue
        merged = {
            **item,
            "refId": ref_id,
            "number": len(merged_sources) + 1,
        }
        merged_sources[ref_id] = merged
        new_sources[ref_id] = merged
    return new_sources


def _sorted_ids(values: Any) -> list[str]:
    """把文档 id 去重后按数值排序，无法转数字时退回字符串排序。"""
    unique = set(values)
    try:
        return [str(value) for value in sorted(unique, key=int)]
    except (TypeError, ValueError):
        return sorted(str(value) for value in unique)


def _format_doc_ids(doc_ids: list[str], limit: int = 6) -> str:
    """文档 id 太多时只展示前几个，避免摘要把整屏占满。"""
    if len(doc_ids) <= limit:
        return ", ".join(doc_ids)
    return f"{', '.join(doc_ids[:limit])} 等"


def _summarize_tool_output(output: Any) -> tuple[str, bool]:
    """根据工具输出生成一行可读摘要，并判断是否属于错误结果。"""
    data = _normalize_tool_output(output)
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except (TypeError, ValueError):
            return _truncate(data), any(hint in data for hint in _ERROR_HINTS)

    if isinstance(data, dict):
        if data.get("error"):
            return _truncate(str(data["error"])), True
        if isinstance(data.get("message"), str):
            summary = _truncate(data["message"])
            return summary, any(hint in summary for hint in _ERROR_HINTS)
        items = list(data.values())
        if items and all(isinstance(item, dict) and "doc_id" in item for item in items):
            doc_ids = _sorted_ids(item["doc_id"] for item in items)
            return f"检索到 {len(items)} 段原文（文档 {_format_doc_ids(doc_ids)}）", False
        return f"返回 {len(data)} 项", False

    if isinstance(data, list):
        if all(isinstance(item, dict) and "id" in item for item in data):
            return f"找到 {len(data)} 份候选文档", False
        return f"返回 {len(data)} 项", False

    if data is None:
        return "已完成", False
    return _truncate(str(data)), False


class ChatService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.session = session
        self.repository = ChatThreadRepository(session)
        self.agent = agent

    async def preflight(self, user_id: int, request: ChatRequest) -> ChatPreflight:
        """流开始前的全部校验：归属、中断幂等、结束只读事务释放连接。"""
        thread = await self.repository.find_owned(request.thread_id, user_id)
        if thread is None:
            raise ChatThreadNotFoundError

        config = trace_config(
            {"configurable": {"thread_id": str(request.thread_id)}},
            user_id=user_id,
            thread_id=str(request.thread_id),
            trace_name="chat.turn",
            tags=["chat"],
        )
        snapshot = await self.agent.aget_state(config)
        pending = _collect_pending_interrupts(snapshot)

        resume = None
        if request.decision:
            missing = [key for key in request.decision if key not in pending]
            if missing:
                raise InterruptConsumedError
            resume = _build_resume(request.decision, pending)

        # 预检查询会开启 autobegin 事务；commit 后连接回到池中，
        # 后续 SSE 流不再占用业务连接。
        await self.session.commit()

        return ChatPreflight(
            config=config,
            resume=resume,
            snapshot=snapshot,
            pending_interrupts=pending,
        )

    async def suggest(self, user_id: int, thread_id: UUID) -> str | None:
        """基于会话最近消息生成一句追问建议；无法生成时返回 None。"""
        if not settings.llm.suggestion_enabled:
            return None

        thread = await self.repository.find_owned(thread_id, user_id)
        if thread is None:
            raise SuggestionThreadNotFoundError

        # 归属校验后归还业务连接，模型调用期间不占用数据库连接
        await self.session.commit()

        config = {"configurable": {"thread_id": str(thread_id)}}
        snapshot = await self.agent.aget_state(config)
        messages = (snapshot.values or {}).get("messages", []) if snapshot else []
        # 续写指令是内部消息，不参与建议生成
        messages = [
            message
            for message in messages
            if not (
                isinstance(message, HumanMessage)
                and message.additional_kwargs.get("continuation")
            )
        ]
        suggestion_config = trace_config(
            user_id=user_id,
            thread_id=str(thread_id),
            trace_name="chat.suggestion",
            tags=["chat", "suggestion"],
        )
        if suggestion_config:
            return await generate_suggestion(messages, config=suggestion_config)
        return await generate_suggestion(messages)

    async def _drop_orphan_tool_calls(
        self,
        config: dict,
        snapshot: Any,
        has_pending_interrupt: bool,
    ) -> None:
        """清理历史里没有对应 ToolMessage 的 AI 工具调用。

        客户端在工具执行期间断开连接时，checkpoint 里会留下「AI 声明了 tool_calls，
        但没有工具结果」的残缺历史，后续请求会被模型以 400 拒绝。这里把这类消息删掉，
        让会话可以继续使用。

        存在待恢复中断时不能清理：此时工具本来就还没返回 ToolMessage。
        """
        if has_pending_interrupt:
            return

        messages = (snapshot.values or {}).get("messages", []) if snapshot else []
        if not messages:
            return

        answered = {
            message.tool_call_id
            for message in messages
            if isinstance(message, ToolMessage)
        }
        orphans = [
            message
            for message in messages
            if isinstance(message, AIMessage)
            and message.tool_calls
            and any(call["id"] not in answered for call in message.tool_calls)
        ]
        if not orphans:
            return

        logger.warning(
            f"发现未完成的工具调用, 已清理: thread_id={config['configurable']['thread_id']}, count={len(orphans)}"
        )
        await self.agent.aupdate_state(
            config,
            {"messages": [RemoveMessage(id=message.id) for message in orphans]},
        )

    async def _persist_partial_reply(
        self,
        config: dict,
        content: str,
        message_id: str,
        sources: dict[str, Any],
        trace_steps: list[TraceStep],
    ) -> None:
        """客户端停止生成时，把已流式输出的回答、来源与思考过程补写进会话状态。"""
        if not content.strip():
            return
        update: dict[str, Any] = {
            "messages": [AIMessage(content=content, id=message_id)],
        }
        if sources:
            update["additional_info"] = {message_id: sources}
        if trace_steps:
            update["trace_info"] = {message_id: trace_steps}
        try:
            # shield：落盘期间即使再次收到取消信号，也尽量写完这半条回答
            await asyncio.shield(self.agent.aupdate_state(config, update))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("保存已停止的部分回答失败")

    @staticmethod
    def _trace_from_tool_event(
        data: dict[str, Any],
        trace_steps: list[TraceStep],
        started_at: dict[str, tuple[float, str]],
    ) -> TraceStep | None:
        """把工具生命周期事件转换为用户可读的思考步骤。

        只暴露统一的步骤名称、状态、耗时和结果摘要，不把内部工具函数名
        或原始调用参数传给前端。
        """
        event_type = data.get("event")
        call_id = data.get("tool_call_id")
        if not call_id:
            return None

        step = next(
            (item for item in reversed(trace_steps) if item.get("id") == call_id),
            None,
        )

        if event_type == "tool-started":
            tool_name = data.get("tool_name") or ""
            params = data.get("input")
            if isinstance(params, str):
                try:
                    params = json.loads(params)
                except (TypeError, ValueError):
                    pass
            started_at[call_id] = (time.monotonic(), tool_name)
            step = {
                "id": call_id,
                "kind": "tool",
                "title": TOOL_LABELS.get(tool_name, "执行工具"),
                "status": "running",
                "toolName": tool_name,
                "params": jsonable_encoder(params) if params is not None else {},
            }
            trace_steps.append(step)
            return step

        started = started_at.pop(call_id, None)
        duration_ms = (
            max(0, int((time.monotonic() - started[0]) * 1000)) if started else None
        )
        tool_name = started[1] if started else (data.get("tool_name") or "")

        if event_type == "tool-finished":
            summary, is_error = _summarize_tool_output(data.get("output"))
            output_text, output_truncated = _format_tool_output(data.get("output"))
            status = "error" if is_error else "done"
        elif event_type == "tool-error":
            summary = _truncate(str(data.get("message") or "工具执行失败"))
            output_text, output_truncated = _format_tool_output(
                data.get("message") or summary
            )
            status = "error"
        else:
            return None

        if step is None:
            step = {
                "id": call_id,
                "kind": "tool",
                "title": TOOL_LABELS.get(tool_name, "执行工具"),
                "status": status,
                "toolName": tool_name,
            }
            trace_steps.append(step)
        step.update(
            {
                "status": status,
                "summary": summary,
                "output": output_text,
                "outputTruncated": output_truncated,
            }
        )
        if duration_ms is not None:
            step["durationMs"] = duration_ms
        return step

    async def stream_chat(
        self,
        user_id: int,
        request: ChatRequest,
        preflight: ChatPreflight,
    ) -> AsyncIterator[ServerSentEvent]:
        # 会话归属与中断校验已在 preflight 完成，这里直接消费结果
        config = preflight.config
        # 上一次流被中断时可能留下孤立 tool_calls，先清理再继续；
        # 存在待恢复中断时跳过，避免误删正在等待恢复的 tool_call。
        await self._drop_orphan_tool_calls(
            config,
            preflight.snapshot,
            preflight.has_pending_interrupt,
        )

        # 2.校验通过后，调用Agent

        # 2.1.准备Agent输入（恢复映射已在预检中校验并注入幂等 id）
        if preflight.resume is not None:
            # 用户在确认框里做了选择：用 Command(resume=...) 从上次中断处继续
            _input = Command(resume=preflight.resume)
        elif request.continuation:
            # 停止后的续写：用隐藏指令驱动模型，历史接口会过滤这条消息
            _input = {
                "messages": [
                    HumanMessage(
                        content=get_prompt_text(CONTINUATION_PROMPT_NAME),
                        additional_kwargs={"continuation": True},
                    )
                ]
            }
        else:
            # 普通新消息
            _input = {"messages": [HumanMessage(content=request.message or "")]}

        context = AgentContext(user_id=user_id)

        usage_prompt = 0
        usage_completion = 0
        usage_total = 0
        usage_found = False
        streamed_chars = 0
        full_chars = 0
        partial_parts: list[str] = []
        full_message_seen = False
        final_message_id: str | None = None
        merged_sources: dict[str, dict[str, Any]] = {}
        trace_steps: list[TraceStep] = []

        # 2.2.使用v3协议获取异步事件流
        try:
            stream = await self.agent.astream_events(
                _input,
                config,
                version="v3",
                # ToolCallTransformer 已由 create_agent 在编译时注册，重复传入会触发投影键冲突
                transformers=[CustomTransformer],
                context=context,
            )

            # 2.2.1.记录工具调用的开始时间
            tool_started: dict[str, tuple[float, str]] = {}

            async for event in stream:
                method = event['method']
                # 判断事件类型，可以是messages、custom、tools等等
                if method == 'messages':
                    data = event['params']['data'][0]
                    if isinstance(data, AIMessage):
                        # 完整的 AI 消息；带 tool_calls 的是中间消息，不算最终回答
                        if not data.tool_calls:
                            full_message_seen = True
                        if data.id:
                            final_message_id = data.id
                        metadata = getattr(data, "usage_metadata", None)
                        if isinstance(metadata, dict):
                            input_tokens = int(metadata.get("input_tokens") or 0)
                            output_tokens = int(metadata.get("output_tokens") or 0)
                            total_tokens = int(metadata.get("total_tokens") or 0)
                            usage_prompt += input_tokens
                            usage_completion += output_tokens
                            usage_total += total_tokens
                            if input_tokens or output_tokens or total_tokens:
                                usage_found = True
                        full_chars = max(full_chars, _content_chars(data.content))
                        yield ServerSentEvent(data=data.content, event="message")
                    elif isinstance(data, dict):
                        delta = data.get("delta") or {}
                        if delta.get("text"):
                            # 流式增量片段：边生成边推给前端
                            streamed_chars += len(delta["text"])
                            partial_parts.append(delta["text"])
                            yield ServerSentEvent(data=delta["text"], event="message")
                        if data.get("event") == "message-start":
                            # v3 协议用 message_id 标识一条新的模型消息
                            message_id = data.get("message_id") or data.get("id")
                            if message_id:
                                final_message_id = message_id

                if method == 'custom':
                    data = event["params"]["data"]
                    if isinstance(data, dict) and data.get("type") == "additional_info":
                        # 合并多次检索的来源：ref id 已在工具内全局唯一，这里按到达顺序编号
                        incoming = data.get("data", {}) or {}
                        new_sources = _merge_new_sources(merged_sources, incoming)
                        if new_sources:
                            yield ServerSentEvent(data=new_sources, event="additional_info")
                    elif isinstance(data, dict) and data.get("type") == "trace":
                        step = data.get("data") or {}
                        if step:
                            trace_steps.append(step)
                            yield ServerSentEvent(data=step, event="trace")

                if method == 'tools':
                    step = self._trace_from_tool_event(
                        event["params"]["data"],
                        trace_steps,
                        tool_started,
                    )
                    if step:
                        yield ServerSentEvent(data=step, event="trace")
                        if (
                            step.get("status") == "error"
                            and step.get("toolName") == RETRIEVAL_TOOL_NAME
                        ):
                            logger.warning("检索工具失败，结束流式回复")
                            yield ServerSentEvent(
                                data=error_envelope(
                                    "STREAM_ERROR",
                                    STREAM_ERROR_MESSAGE,
                                ),
                                event="error",
                            )
                            return

            # 3.如果 Graph 在中途被 interrupt 暂停，把带 id 的待确认内容推给前端
            interrupts = await stream.interrupts()
            for item in interrupts:
                yield ServerSentEvent(
                    data={"id": item.id, "value": item.value},
                    event="interrupt",
                )

            # 4.把来源与思考过程按消息 id 写回 Agent 状态，刷新页面后还能显示。
            # 中断挂起时不能写：aupdate_state 会生成新的 checkpoint，
            # 待恢复的 __interrupt__ 留在旧 checkpoint 上，确认时会报中断已消费。
            if not interrupts:
                state_update: dict[str, Any] = {}
                if final_message_id and merged_sources:
                    state_update["additional_info"] = {
                        final_message_id: merged_sources
                    }
                if final_message_id and trace_steps:
                    state_update["trace_info"] = {final_message_id: trace_steps}
                if state_update:
                    await self.agent.aupdate_state(config, state_update)
        except asyncio.CancelledError:
            # 客户端停止生成或断开连接：把已流出的内容补写进会话，避免刷新后丢失
            if partial_parts and not full_message_seen:
                await self._persist_partial_reply(
                    config,
                    "".join(partial_parts),
                    final_message_id or str(uuid4()),
                    merged_sources,
                    trace_steps,
                )
            raise
        except (APITimeoutError, TimeoutError):
            logger.warning("流式对话模型响应超时")
            yield ServerSentEvent(
                data=error_envelope("LLM_TIMEOUT", LLM_TIMEOUT_MESSAGE),
                event="error",
            )
            return
        except ApplicationError as exc:
            logger.warning(
                f"流式对话业务异常: code={exc.code}, message={exc.message}"
            )
            yield ServerSentEvent(
                data=error_envelope(
                    exc.code,
                    exc.message,
                    jsonable_encoder(exc.details) if exc.details is not None else None,
                ),
                event="error",
            )
            return
        except Exception:
            logger.exception("流式对话发生未捕获异常")
            yield ServerSentEvent(
                data=error_envelope("STREAM_ERROR", STREAM_ERROR_MESSAGE),
                event="error",
            )
            return

        usage = _build_usage(
            request,
            prompt_tokens=usage_prompt,
            completion_tokens=usage_completion,
            total_tokens=usage_total,
            usage_found=usage_found,
            streamed_chars=streamed_chars,
            full_chars=full_chars,
        )
        yield ServerSentEvent(data=usage, event="usage")

        # 2.6.返回结束标识
        yield ServerSentEvent(data="[DONE]", event="done")

