import asyncio
import json
from types import SimpleNamespace

import pytest
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.middleware._message_eviction import _offload_tool_message_content
from deepagents.middleware.filesystem import NUM_CHARS_PER_TOKEN
from deepagents.middleware.summarization import (
    SUMMARIZATION_EVENT_KEY,
    SummarizationMiddleware,
    SummarizationToolMiddleware,
)
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import app.agents.deep_ops as deep_ops
from app.agents.prompts import SUMMARY_PROMPT
from app.core.config import APP_ROOT

DRILL_TRIGGER = ("tokens", 50000)
DRILL_KEEP = ("messages", 6)
REPORTS_DIR = APP_ROOT / "reports"
REPORT_PATH = REPORTS_DIR / "ctx_compare.md"
KEY_FACTS = "[ref-a1b2-001] MML ADD CELL: 指标 接通率 网元 gNB-001 用户约束 保持功率不超过20kW"


def _fake_summary(messages):
    return f"会话目标与保留信息：{KEY_FACTS}"


def _drill_messages(rounds: int = 20) -> list:
    messages = []
    for index in range(rounds):
        messages.append(
            HumanMessage(
                content=(
                    f"第{index}轮用户问题 "
                    + "用户约束: 保持功率不超过20kW " * 500
                )
            )
        )
        messages.append(
            AIMessage(
                content=(
                    f"第{index}轮回答 [ref-a1b2-001] "
                    f"MML ADD CELL: 指标 接通率 网元 gNB-00{index} "
                    + "细节 " * 3000
                )
            )
        )
    return messages


def _drill_middleware(tmp_path, trigger=DRILL_TRIGGER, keep=DRILL_KEEP):
    return SummarizationMiddleware(
        deep_ops._build_model(),
        backend=FilesystemBackend(root_dir=tmp_path, virtual_mode=True),
        trigger=trigger,
        keep=keep,
        trim_tokens_to_summarize=None,
        summary_prompt=SUMMARY_PROMPT,
        summarizer=_fake_summary,
    )


def _high_water_messages() -> list:
    messages = _drill_messages()
    messages[-1] = AIMessage(
        content=messages[-1].content,
        usage_metadata={
            "input_tokens": 50000,
            "output_tokens": 100,
            "total_tokens": 50100,
        },
        response_metadata={"model_provider": "deepseek"},
    )
    return messages


def test_summary_prompt_keeps_critical_facts():
    for keyword in (
        "{messages}",
        "[ref-",
        "[web-",
        "MML",
        "指标",
        "网元",
        "用户约束",
        "不得引入",
    ):
        assert keyword in SUMMARY_PROMPT

    formatted = SUMMARY_PROMPT.format(messages="一段对话")
    assert "一段对话" in formatted


def test_production_summarization_parameters_are_visible():
    assert deep_ops.SUMMARY_TRIGGER == ("fraction", 0.85)
    assert deep_ops.SUMMARY_KEEP == ("fraction", 0.10)
    assert deep_ops.SUMMARY_TRIM_TOKENS is None


def test_init_advisor_replaces_default_summary_and_adds_compact_tool(monkeypatch):
    captured = {}

    def fake_create_deep_agent(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(deep_ops, "create_deep_agent", fake_create_deep_agent)

    asyncio.run(deep_ops.init_advisor())

    middleware = captured["middleware"]
    summaries = [
        item for item in middleware if isinstance(item, SummarizationMiddleware)
    ]
    tools = [
        item for item in middleware if isinstance(item, SummarizationToolMiddleware)
    ]
    assert len(summaries) == 1
    assert len(tools) == 1
    summary = summaries[0]
    assert summary.name == "SummarizationMiddleware"
    assert summary._lc_helper.keep == ("fraction", 0.1)
    assert summary._lc_helper.trim_tokens_to_summarize is None
    assert summary._lc_helper.summary_prompt == SUMMARY_PROMPT
    assert summary._lc_helper._trigger_clauses == [{"fraction": 0.85}]
    assert summary._backend is captured["backend"]
    assert "interrupt_on" not in captured
    assert tools[0].tools[0].name == "compact_conversation"


def test_manual_compaction_rejects_low_watermark(tmp_path):
    summarization = _drill_middleware(tmp_path)
    compact = SummarizationToolMiddleware(summarization)
    messages = _drill_messages()[:2]

    result = compact._run_compact(
        SimpleNamespace(
            state={"messages": messages},
            tool_call_id="low",
        )
    )

    assert "Nothing to compact yet" in result.update["messages"][0].content
    assert SUMMARIZATION_EVENT_KEY not in result.update


def test_manual_compaction_succeeds_and_keeps_originals(tmp_path):
    summarization = _drill_middleware(tmp_path)
    compact = SummarizationToolMiddleware(summarization)
    messages = _high_water_messages()

    result = compact._run_compact(
        SimpleNamespace(
            state={"messages": messages},
            tool_call_id="high",
        )
    )

    event = result.update[SUMMARIZATION_EVENT_KEY]
    summary_message = event["summary_message"]
    assert "[ref-a1b2-001]" in summary_message.content
    assert "MML" in summary_message.content
    assert "指标" in summary_message.content
    assert "网元" in summary_message.content
    assert "用户约束" in summary_message.content
    assert summary_message.additional_kwargs["lc_source"] == "summarization"
    assert event["file_path"]
    assert len(messages) == 40
    assert "Conversation compacted" in result.update["messages"][0].content
    history_dir = tmp_path / "conversation_history"
    assert history_dir.exists()
    assert any(history_dir.iterdir())


def test_context_compaction_drill_writes_report(tmp_path, monkeypatch):
    summarization = _drill_middleware(tmp_path)
    messages = _drill_messages()

    before = summarization.token_counter(messages)
    triggered = summarization._should_summarize(messages, before)
    cutoff = summarization._determine_cutoff_index(messages)
    to_summarize, kept = summarization._partition_messages(messages, cutoff)
    summary = summarization._create_summary(to_summarize)
    summary_message = summarization._build_new_messages_with_path(
        summary,
        None,
    )[0]
    after = summarization.token_counter([summary_message, *kept])

    assert triggered is True
    assert before > DRILL_TRIGGER[1]
    assert after < before
    assert "[ref-a1b2-001]" in summary
    assert "MML" in summary
    assert "指标" in summary

    compact = SummarizationToolMiddleware(summarization)
    low = compact._run_compact(
        SimpleNamespace(
            state={"messages": messages[:2]},
            tool_call_id="low",
        )
    )
    high_messages = _high_water_messages()
    high = compact._run_compact(
        SimpleNamespace(
            state={"messages": high_messages},
            tool_call_id="high",
        )
    )

    assert "Nothing to compact yet" in low.update["messages"][0].content
    assert SUMMARIZATION_EVENT_KEY in high.update

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report = "\n".join(
        [
            "# Context compaction drill",
            "",
            f"- Production trigger: {deep_ops.SUMMARY_TRIGGER}",
            f"- Production keep: {deep_ops.SUMMARY_KEEP}",
            f"- Production trim_tokens_to_summarize: {deep_ops.SUMMARY_TRIM_TOKENS}",
            f"- Drill trigger: {DRILL_TRIGGER}",
            f"- Drill keep: {DRILL_KEEP}",
            "- Rounds: 20",
            f"- Tokens before: {before}",
            f"- Summary triggered: {triggered}",
            f"- Cutoff index: {cutoff}",
            f"- Messages summarized: {len(to_summarize)}",
            f"- Messages kept: {len(kept)}",
            f"- Tokens after: {after}",
            f"- Summary retains: {KEY_FACTS}",
            "- Manual compact low watermark: rejected (Nothing to compact yet)",
            "- Manual compact high watermark: succeeded; _summarization_event present",
            f"- Original messages retained: {len(high_messages)}",
            "- 20k tool result preview: head 5 lines + tail 5 lines; full content on disk",
            "",
        ]
    )
    REPORT_PATH.write_text(report, encoding="utf-8")

    assert REPORT_PATH.read_text(encoding="utf-8") == report
    assert deep_ops.SUMMARY_TRIGGER == ("fraction", 0.85)
    assert deep_ops.SUMMARY_KEEP == ("fraction", 0.10)
    assert deep_ops.SUMMARY_TRIM_TOKENS is None
    assert not (APP_ROOT / "large_tool_results").exists()


def test_large_tool_result_preview_has_only_head_and_tail(tmp_path):
    backend = FilesystemBackend(root_dir=tmp_path, virtual_mode=True)
    lines = [
        f"line {index} " + "x" * 4000
        for index in range(20)
    ]
    content = "\n".join(lines) + "\n"
    assert len(content) > NUM_CHARS_PER_TOKEN * 20000
    message = ToolMessage(
        content=content,
        tool_call_id="call-1",
        name="search_5g_web",
    )

    replacement = _offload_tool_message_content(
        message,
        content,
        backend,
        "/large_tool_results",
    )

    assert replacement is not None
    stored = tmp_path / "large_tool_results" / "call-1"
    assert stored.read_text(encoding="utf-8") == content
    assert "line 0 " in replacement.content
    assert "line 4 " in replacement.content
    assert "line 15 " in replacement.content
    assert "line 19 " in replacement.content
    assert "line 10 " not in replacement.content
    assert "large_tool_results/call-1" in replacement.content
