import os

from app.core.config import settings


def test_settings_come_from_fake_env():
    assert settings.app.name == "test-agent-service"
    assert settings.llm.chat_model == "test-chat-model"
    assert settings.llm.api_key == os.environ["DEEPSEEK_API_KEY"]
    assert settings.db.host == "test-db-host"
    assert settings.db.name == "test-db"
    assert settings.rag.mineru_token == os.environ["MINERU_TOKEN"]
