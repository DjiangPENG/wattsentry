from app.core.config import settings


def test_settings_come_from_fake_env():
    assert settings.app.name == "test-agent-service"
    assert settings.llm.chat_model == "test-chat-model"
    assert settings.llm.api_key == "test-deepseek-key"
    assert settings.db.host == "test-db-host"
    assert settings.db.name == "test-db"
    assert settings.rag.mineru_token == "test-mineru-token"
