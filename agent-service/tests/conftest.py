import os
import secrets
import socket
import sys
from pathlib import Path

import pytest
from pydantic_settings.sources import DotEnvSettingsSource

# 让 `pytest` 与 `python -m pytest` 都能导入 app 包
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# 测试不读取 .env：直接禁用 pydantic-settings 的 dotenv 读取
DotEnvSettingsSource._read_env_files = lambda self: {}

# 必须在导入 app.core.config 之前注入，Settings() 在 import 时就会实例化
FAKE_ENV = {
    "APP_NAME": "test-agent-service",
    "APP_HOST": "127.0.0.1",
    "APP_PORT": "8300",
    "DEEPSEEK_API_KEY": f"test-{secrets.token_urlsafe(16)}",
    "CHAT_MODEL": "test-chat-model",
    "JWT_SECRET": secrets.token_urlsafe(32),
    "MINERU_TOKEN": f"test-{secrets.token_urlsafe(16)}",
    "DB_HOST": "test-db-host",
    "DB_PORT": "5433",
    "DB_NAME": "test-db",
    "DB_USER": "test-user",
    "DB_PASSWORD": f"test-{secrets.token_urlsafe(16)}",
    "DB_ECHO": "false",
    "MILVUS_HOST": "127.0.0.1",
    "MILVUS_PORT": "19530",
    "RAG_COLLECTION": "test_docs",
    "LOGGING_LEVEL": "INFO",
}
os.environ.update(FAKE_ENV)


def _blocked_connect(*args, **kwargs):
    raise AssertionError("测试中禁止访问网络或数据库")


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    """任何意外的网络/数据库连接都会让对应用例直接失败。"""
    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked_connect)
    monkeypatch.setattr(socket, "create_connection", _blocked_connect)


@pytest.fixture
def rag_pipeline(monkeypatch):
    """使用生产同源的切分配置，但不初始化真实模型。"""
    import app.rag.pipeline as pipeline_module

    monkeypatch.setattr(
        pipeline_module,
        "init_chat_model",
        lambda *args, **kwargs: object(),
    )
    return pipeline_module.RAGPipeline(vector_store=object())


@pytest.fixture
def knowledge_doc():
    from app.modules.document.models import KnowledgeDoc

    return KnowledgeDoc(id=7, doc_name="battery.md")
