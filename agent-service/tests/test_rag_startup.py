import asyncio

import app.infra.database as database_module
import app.main as main_module
import app.rag.runtime as runtime_module
from app.core.config import settings


def _patch_lifespan_dependencies(monkeypatch):
    async def fake_check_database():
        return None

    async def fake_close_database():
        return None

    async def fake_init_checkpointer():
        return object()

    async def fake_close_checkpointer():
        return None

    async def fake_init_orchestrator(checkpointer=None):
        return object()

    monkeypatch.setattr(database_module, "check_database", fake_check_database)
    monkeypatch.setattr(database_module, "close_database", fake_close_database)
    monkeypatch.setattr(main_module, "init_checkpointer", fake_init_checkpointer)
    monkeypatch.setattr(main_module, "close_checkpointer", fake_close_checkpointer)
    monkeypatch.setattr(main_module, "init_orchestrator", fake_init_orchestrator)


def test_lifespan_skips_warmup_by_default(monkeypatch):
    _patch_lifespan_dependencies(monkeypatch)
    monkeypatch.setattr(settings.rag, "warmup_on_startup", False)
    monkeypatch.setattr(runtime_module, "_runtime", None)
    monkeypatch.setattr(
        runtime_module,
        "warmup_rag",
        lambda: (_ for _ in ()).throw(AssertionError("默认不应预热")),
    )
    monkeypatch.delattr(main_module.app.state, "rag_warmup", raising=False)

    async def run():
        async with main_module.lifespan(main_module.app):
            pass

    asyncio.run(run())

    assert getattr(main_module.app.state, "rag_warmup", None) is None


def test_lifespan_starts_warmup_without_waiting_and_cancels_on_shutdown(monkeypatch):
    _patch_lifespan_dependencies(monkeypatch)
    monkeypatch.setattr(settings.rag, "warmup_on_startup", True)
    monkeypatch.setattr(runtime_module, "_runtime", None)

    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def fake_warmup():
        started.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(runtime_module, "warmup_rag", fake_warmup)

    async def run():
        async with main_module.lifespan(main_module.app):
            await asyncio.wait_for(started.wait(), timeout=1)
            assert not main_module.app.state.rag_warmup.done()

    asyncio.run(run())

    assert cancelled.is_set()
