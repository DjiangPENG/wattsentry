from scripts import fault_drill


def test_parse_sse_block_reads_event_and_data():
    event, data = fault_drill.parse_sse_block(
        'event: error\ndata: {"code": "LLM_TIMEOUT"}'
    )

    assert event == "error"
    assert data == '{"code": "LLM_TIMEOUT"}'


def test_summarize_stream_extracts_error_code_and_tail():
    raw_lines = [
        "event: trace",
        'data: {"id": "intent"}',
        "",
        "event: error",
        'data: {"code": "LLM_TIMEOUT", "message": "timeout"}',
        "",
    ]

    summary = fault_drill.summarize_stream(raw_lines)

    assert summary["has_error"] is True
    assert summary["error_code"] == "LLM_TIMEOUT"
    assert summary["done"] is False
    assert "event: error" in summary["tail"]


def test_summarize_stream_detects_message_and_done():
    raw_lines = [
        "event: message",
        'data: "你好"',
        "",
        "event: done",
        'data: "[DONE]"',
        "",
    ]

    summary = fault_drill.summarize_stream(raw_lines)

    assert summary["has_error"] is False
    assert summary["has_message"] is True
    assert summary["done"] is True


def test_render_report_contains_required_fields():
    fault = fault_drill._empty_result()
    fault.update(
        {
            "status_code": 200,
            "has_error": True,
            "error_code": "LLM_TIMEOUT",
            "elapsed_ms": 180000,
            "tail": "event: error",
        }
    )
    recovery = fault_drill._empty_result()
    recovery.update({"status_code": 200, "done": True, "elapsed_ms": 1000})

    report = fault_drill.render_report(
        "llm_timeout",
        {
            "generated_at": "2026-12-03T00:00:00+00:00",
            "fault_backend": "http://127.0.0.1:8311",
            "fault_health": 200,
            "fault": fault,
            "recovery_backend": "http://127.0.0.1:8312",
            "recovery_health": 200,
            "recovery": recovery,
            "passed": True,
            "reasons": [],
        },
    )

    assert "case: llm_timeout" in report
    assert "error_code: LLM_TIMEOUT" in report
    assert "has_error: True" in report
    assert "result: PASS" in report
    assert "recovery_has_error: False" in report
