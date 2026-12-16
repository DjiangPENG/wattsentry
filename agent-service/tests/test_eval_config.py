from app.core.config import EvalSettings, settings


def test_eval_settings_defaults(monkeypatch):
    for name in (
        "JUDGE_MODEL",
        "DEEPSEEK_BASE_URL",
        "DASHSCOPE_EMBED_MODEL",
        "DASHSCOPE_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)

    eval_settings = EvalSettings()

    assert eval_settings.judge_model == "deepseek-flash"
    assert eval_settings.deepseek_base_url == "https://api.deepseek.com"
    assert eval_settings.dashscope_embed_model == "text-embedding-v4"
    assert (
        eval_settings.dashscope_base_url
        == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )


def test_eval_settings_env_override(monkeypatch):
    monkeypatch.setenv("JUDGE_MODEL", "custom-judge")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://judge.example.com")
    monkeypatch.setenv("DASHSCOPE_EMBED_MODEL", "custom-embed")
    monkeypatch.setenv("DASHSCOPE_BASE_URL", "https://embed.example.com")

    eval_settings = EvalSettings()

    assert eval_settings.judge_model == "custom-judge"
    assert eval_settings.deepseek_base_url == "https://judge.example.com"
    assert eval_settings.dashscope_embed_model == "custom-embed"
    assert eval_settings.dashscope_base_url == "https://embed.example.com"


def test_settings_exposes_eval_group():
    assert settings.eval.judge_model
    assert settings.eval.deepseek_base_url.startswith("https://")
    assert settings.eval.dashscope_embed_model
