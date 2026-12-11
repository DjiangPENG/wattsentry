import asyncio

import pytest

import app.core.observability as observability
from app.core import prompt_management
from app.core.prompt_management import (
    CONTEXT_SUMMARY_PROMPT,
    PROMPT_SPECS,
    _reset_prompts,
    get_prompt_text,
    initialize_prompts,
    prompt_model_metadata,
    prompt_versions,
)


@pytest.fixture(autouse=True)
def reset_snapshot():
    _reset_prompts()
    yield
    _reset_prompts()


def test_prompt_specs_cover_all_prompts():
    names = [spec.name for spec in PROMPT_SPECS]

    assert len(PROMPT_SPECS) == 11
    assert len(set(names)) == len(names)
    assert all(spec.default.strip() for spec in PROMPT_SPECS)
    assert all(spec.name.startswith("wattsentry/") for spec in PROMPT_SPECS)


def test_initialize_prompts_uses_code_defaults_when_disabled(monkeypatch):
    monkeypatch.setattr(observability, "get_langfuse", lambda: None)

    asyncio.run(initialize_prompts())

    for spec in PROMPT_SPECS:
        info = prompt_management.get_prompt_info(spec.name)
        assert info.source == "code"
        assert info.version == 0
        assert info.text.strip()

    summary = get_prompt_text(CONTEXT_SUMMARY_PROMPT)
    assert "{messages}" in summary
    assert "{{messages}}" not in summary
    assert set(prompt_versions().values()) == {0}


class _FakePrompt:
    def __init__(self, text, version=3, is_fallback=False):
        self.prompt = text
        self.version = version
        self.is_fallback = is_fallback

    def get_langchain_prompt(self):
        return self.prompt.replace("{{messages}}", "{messages}")


class _FakeClient:
    def __init__(self, failing_names=()):
        self.failing_names = set(failing_names)

    def get_prompt(self, name, **_kwargs):
        if name in self.failing_names:
            raise RuntimeError("langfuse unavailable")
        if name == CONTEXT_SUMMARY_PROMPT:
            return _FakePrompt("压缩摘要\n\n<messages>\n{{messages}}\n</messages>")
        return _FakePrompt(f"custom prompt for {name}")


def test_initialize_prompts_falls_back_per_prompt_on_error(monkeypatch):
    failing = "wattsentry/subagent-web"
    monkeypatch.setattr(observability, "get_langfuse", lambda: _FakeClient({failing}))

    asyncio.run(initialize_prompts())

    failed_info = prompt_management.get_prompt_info(failing)
    assert failed_info.source == "code"
    assert failed_info.text.strip()

    ok_info = prompt_management.get_prompt_info("wattsentry/advisor-system")
    assert ok_info.source == "langfuse"
    assert ok_info.version == 3
    assert ok_info.text == "custom prompt for wattsentry/advisor-system"

    assert "{messages}" in get_prompt_text(CONTEXT_SUMMARY_PROMPT)
    assert "{{messages}}" not in get_prompt_text(CONTEXT_SUMMARY_PROMPT)


def test_prompt_model_metadata_reflects_snapshot(monkeypatch):
    monkeypatch.setattr(observability, "get_langfuse", lambda: _FakeClient())
    asyncio.run(initialize_prompts())

    metadata = prompt_model_metadata("wattsentry/advisor-system")

    assert metadata == {
        "prompt_name": "wattsentry/advisor-system",
        "prompt_version": 3,
        "prompt_source": "langfuse",
    }
