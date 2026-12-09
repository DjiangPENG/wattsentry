import asyncio
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

import app.rag.runtime as runtime_module


class _FakeEmbeddings:
    pass


class _FakeClient:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _FakeVectorStore:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.client = _FakeClient()


class _FakePipeline:
    def __init__(self, vector_store) -> None:
        self.vector_store = vector_store
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _FakeRetriever:
    def __init__(self, vector_store) -> None:
        self.vector_store = vector_store


@pytest.fixture
def fake_runtime(monkeypatch):
    calls = {"embeddings": 0, "milvus": 0, "pipeline": 0, "retriever": 0}

    def build_embeddings():
        calls["embeddings"] += 1
        return _FakeEmbeddings()

    def build_milvus(**kwargs):
        calls["milvus"] += 1
        return _FakeVectorStore(**kwargs)

    def build_pipeline(vector_store):
        calls["pipeline"] += 1
        return _FakePipeline(vector_store)

    def build_retriever(vector_store):
        calls["retriever"] += 1
        return _FakeRetriever(vector_store)

    monkeypatch.setattr(runtime_module, "build_embeddings", build_embeddings)
    monkeypatch.setattr(runtime_module, "Milvus", build_milvus)
    monkeypatch.setattr(runtime_module, "RAGPipeline", build_pipeline)
    monkeypatch.setattr(runtime_module, "ParentChunkRetriever", build_retriever)
    monkeypatch.setattr(runtime_module, "_runtime", None)
    return calls


def test_get_rag_is_lazy_and_singleton(fake_runtime):
    assert fake_runtime == {
        "embeddings": 0,
        "milvus": 0,
        "pipeline": 0,
        "retriever": 0,
    }

    first = runtime_module.get_rag()
    assert fake_runtime["embeddings"] == 1
    assert fake_runtime["milvus"] == 1
    assert fake_runtime["pipeline"] == 1
    assert fake_runtime["retriever"] == 1

    second = runtime_module.get_rag()
    assert second is first
    assert fake_runtime["milvus"] == 1


def test_close_rag_without_init_is_noop(fake_runtime):
    runtime_module.close_rag()

    assert runtime_module._runtime is None
    assert fake_runtime == {
        "embeddings": 0,
        "milvus": 0,
        "pipeline": 0,
        "retriever": 0,
    }


def test_close_rag_closes_and_allows_rebuild(fake_runtime):
    first = runtime_module.get_rag()
    runtime_module.close_rag()

    assert first.pipeline.closed is True
    assert first.vector_store.client.closed is True
    assert runtime_module._runtime is None

    second = runtime_module.get_rag()
    assert second is not first
    assert fake_runtime["milvus"] == 2


def test_lifespan_does_not_build_rag(monkeypatch):
    import app.infra.database as database_module
    import app.main as main_module

    calls = {"build": 0}

    def fake_build():
        calls["build"] += 1
        raise AssertionError("lifespan 不应初始化 RAG")

    async def fake_check_database():
        return None

    async def fake_close_database():
        return None

    async def fake_init_checkpointer():
        return object()

    async def fake_close_checkpointer():
        return None

    fake_agent = object()

    async def fake_init_orchestrator(checkpointer=None):
        return fake_agent

    monkeypatch.setattr(runtime_module, "_build_runtime", fake_build)
    monkeypatch.setattr(runtime_module, "_runtime", None)
    monkeypatch.setattr(database_module, "check_database", fake_check_database)
    monkeypatch.setattr(database_module, "close_database", fake_close_database)
    monkeypatch.setattr(main_module, "init_checkpointer", fake_init_checkpointer)
    monkeypatch.setattr(main_module, "close_checkpointer", fake_close_checkpointer)
    monkeypatch.setattr(main_module, "init_orchestrator", fake_init_orchestrator)

    async def run_lifespan():
        async with main_module.lifespan(main_module.app):
            pass

    asyncio.run(run_lifespan())

    assert calls["build"] == 0
    assert runtime_module._runtime is None
    assert main_module.app.state.agent is fake_agent


def test_import_app_main_without_milvus():
    project_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(project_root),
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
            "MILVUS_HOST": "203.0.113.1",
            "MILVUS_PORT": "19530",
            "RAG_COLLECTION": "test_docs",
            "RAG_EMBEDDING_DEVICE": "cpu",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "LOGGING_LEVEL": "INFO",
        }
    )
    code = (
        "import sys, app.main; "
        "import app.agents.intent_router as intent_router; "
        "assert 'app.rag.runtime' not in sys.modules, 'runtime imported at startup'; "
        "assert intent_router._router is None, 'intent router initialized at import'; "
        "print('ok')"
    )

    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout
