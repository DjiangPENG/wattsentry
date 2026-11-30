import json

from langchain_core.messages import ToolMessage

from app.modules.chat import service


def test_merge_new_sources_assigns_sequential_numbers():
    merged = {}
    incoming_item = {"doc_id": 1}
    incoming = {"ref-a-001": incoming_item, "ref-a-002": {"doc_id": 2}}

    new_sources = service._merge_new_sources(merged, incoming)

    assert new_sources == {
        "ref-a-001": {"doc_id": 1, "refId": "ref-a-001", "number": 1},
        "ref-a-002": {"doc_id": 2, "refId": "ref-a-002", "number": 2},
    }
    assert merged == new_sources
    assert incoming_item == {"doc_id": 1}


def test_merge_new_sources_skips_duplicates_and_continues_numbering():
    merged = {}
    service._merge_new_sources(
        merged,
        {"ref-a-001": {"doc_id": 1}, "ref-a-002": {"doc_id": 2}},
    )

    new_sources = service._merge_new_sources(
        merged,
        {
            "ref-a-001": {"doc_id": 99},
            "ref-b-001": {"doc_id": 3},
            "not-a-dict": "ignored",
        },
    )

    assert new_sources == {
        "ref-b-001": {"doc_id": 3, "refId": "ref-b-001", "number": 3},
    }
    assert merged["ref-a-001"]["doc_id"] == 1
    assert "not-a-dict" not in merged


def test_merge_new_sources_with_empty_input():
    merged = {"ref-a-001": {"doc_id": 1, "refId": "ref-a-001", "number": 1}}

    assert service._merge_new_sources(merged, {}) == {}
    assert len(merged) == 1


def test_sorted_ids_deduplicates_and_sorts_numerically():
    assert service._sorted_ids([10, 2, "3", 2]) == ["2", "3", "10"]


def test_sorted_ids_falls_back_to_string_sort():
    assert service._sorted_ids(["b", "a", "10"]) == ["10", "a", "b"]


def test_format_doc_ids_truncates_after_six():
    assert service._format_doc_ids(["1", "2", "3", "4", "5", "6"]) == (
        "1, 2, 3, 4, 5, 6"
    )
    assert service._format_doc_ids(["1", "2", "3", "4", "5", "6", "7"]) == (
        "1, 2, 3, 4, 5, 6 等"
    )


def test_render_tool_data_formats_retrieved_sources():
    data = {
        "ref-a-001": {
            "doc_id": 7,
            "doc_name": "battery.pdf",
            "section_path": ["第一章", "1.1 巡检"],
            "content": "巡检正文。",
        },
        "ref-a-002": {
            "doc_id": 8,
            "doc_name": "",
            "section_path": [],
            "content": "安全正文。",
        },
    }

    assert service._render_tool_data(data) == (
        "[ref-a-001] 文档 7 · battery.pdf · 第一章 / 1.1 巡检\n巡检正文。\n\n"
        "[ref-a-002] 文档 8 · \n安全正文。"
    )


def test_render_tool_data_formats_candidate_documents():
    data = [
        {"id": 1, "name": "设备手册", "doc_type": "manual"},
        {"id": 2, "name": None, "doc_type": None},
    ]

    assert service._render_tool_data(data) == "[1] 设备手册（manual）\n[2] （）"


def test_render_tool_data_falls_back_to_json():
    assert service._render_tool_data({"foo": "bar"}) == '{\n  "foo": "bar"\n}'


def test_summarize_retrieved_sources():
    data = {
        "ref-a-001": {"doc_id": 1},
        "ref-a-002": {"doc_id": 2},
    }

    assert service._summarize_tool_output(data) == (
        "检索到 2 段原文（文档 1, 2）",
        False,
    )
    assert service._summarize_tool_output(json.dumps(data)) == (
        "检索到 2 段原文（文档 1, 2）",
        False,
    )


def test_summarize_error_and_message_outputs():
    assert service._summarize_tool_output({"error": "检索失败"}) == (
        "检索失败",
        True,
    )
    assert service._summarize_tool_output({"message": "文档检索超时"}) == (
        "文档检索超时",
        True,
    )
    assert service._summarize_tool_output(None) == ("已完成", False)
    assert service._summarize_tool_output("普通结果") == ("普通结果", False)


def test_summarize_candidate_documents():
    data = [{"id": 1}, {"id": 2}]

    assert service._summarize_tool_output(data) == ("找到 2 份候选文档", False)


def test_normalize_tool_output_unwraps_tool_message():
    message = ToolMessage(content="工具结果", tool_call_id="call-1")

    assert service._normalize_tool_output(message) == "工具结果"


def test_normalize_tool_output_unwraps_constructor_payload():
    payload = {
        "type": "constructor",
        "id": ["langchain", "messages", "ToolMessage"],
        "kwargs": {"content": "构造结果"},
    }

    assert service._normalize_tool_output(payload) == "构造结果"


def test_normalize_tool_output_passes_through_other_values():
    payload = {"doc_id": 1}

    assert service._normalize_tool_output(payload) is payload


def test_truncate_collapses_whitespace_and_limits_length():
    assert service._truncate("第一行\n  第二行") == "第一行 第二行"
    assert service._truncate("x" * 130) == "x" * 120 + "…"
