import asyncio
import importlib.metadata as metadata
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.middleware._message_eviction import _offload_tool_message_content
from deepagents.middleware.filesystem import NUM_CHARS_PER_TOKEN
from deepagents.middleware.subagents import (
    GENERAL_PURPOSE_SUBAGENT,
    SubAgentMiddleware,
)
from langchain.agents.middleware import TodoListMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

import app.agents.deep_ops as deep_ops
import app.agents.tools as tools
from app.agents import prompts
from app.agents.schemas import AgentContext
from app.core.config import APP_ROOT
from app.modules.chat import service
from app.modules.chat.schemas import ChatRequest
from app.modules.ops_plan.schemas import OpsPlanCreate, OpsPlanItemCreate
from app.rag.assembly import AssemblyResult

MINIMUMS = {
    "langchain": (1, 5, 2),
    "langchain-core": (1, 8, 5),
    "langgraph": (1, 2, 24),
    "langchain-anthropic": (1, 7, 13),
}


def _version_tuple(value: str) -> tuple[int, ...]:
    parts = []
    for part in value.split(".")[:3]:
        digits = "".join(ch for ch in part if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts)


def test_package_versions(capsys):
    packages = [
        "deepagents",
        "langchain",
        "langchain-core",
        "langgraph",
        "langchain-anthropic",
    ]
    versions = {package: metadata.version(package) for package in packages}
    for package in packages:
        print(f"{package} {versions[package]}")

    assert versions["deepagents"] == "0.7.43"
    for package, minimum in MINIMUMS.items():
        assert _version_tuple(versions[package]) >= minimum

    output = capsys.readouterr().out
    for package in packages:
        assert f"{package} " in output


def test_prompts_cover_subagents_and_citations():
    text = prompts.SYSTEM_PROMPT
    for keyword in [
        "knowledge",
        "catalog",
        "web",
        "writer",
        "write_todos",
        "save_ops_plan",
        "[ref-",
        "[web-",
    ]:
        assert keyword in text
    for prompt in (
        prompts.KNOWLEDGE_PROMPT,
        prompts.CATALOG_PROMPT,
        prompts.WEB_PROMPT,
        prompts.WRITER_PROMPT,
    ):
        assert prompt.strip()


def _tool_names(spec: dict) -> set[str]:
    return {tool.name for tool in spec["tools"]}


def test_subagent_tool_isolation():
    subagents = {spec["name"]: spec for spec in deep_ops.build_subagents()}

    assert set(subagents) == {"knowledge", "catalog", "web", "writer"}
    assert _tool_names(subagents["knowledge"]) == {"retrieve_document_chunks"}
    assert _tool_names(subagents["catalog"]) == {"query_candidate_documents"}
    assert _tool_names(subagents["web"]) == {"search_5g_web"}
    assert subagents["writer"]["tools"] == []


def test_task_description_lists_business_subagents_and_general_purpose():
    model = deep_ops._build_model()
    specs = [
        {**spec, "model": model}
        for spec in deep_ops.build_subagents()
    ]
    specs.append(
        {**GENERAL_PURPOSE_SUBAGENT, "model": model, "tools": []}
    )

    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        middleware = SubAgentMiddleware(
            subagents=specs,
            backend=FilesystemBackend(root_dir=tmp, virtual_mode=True),
        )

    description = middleware.tools[0].description
    for name in (
        "knowledge",
        "catalog",
        "web",
        "writer",
        "general-purpose",
    ):
        assert f"- {name}:" in description


def test_init_advisor_configures_deep_agent(monkeypatch):
    captured = {}

    def fake_create_deep_agent(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(deep_ops, "create_deep_agent", fake_create_deep_agent)

    asyncio.run(deep_ops.init_advisor())

    assert "interrupt_on" not in captured
    assert captured["memory"] == ["/AGENTS.md"]
    assert captured["state_schema"] is deep_ops.DeepOpsState
    assert captured["context_schema"] is AgentContext
    assert len(captured["subagents"]) == 4
    assert isinstance(captured["backend"], FilesystemBackend)
    assert captured["backend"].cwd == APP_ROOT.parent.resolve()
    assert any(
        isinstance(item, TodoListMiddleware)
        for item in captured["middleware"]
    )
    assert captured["permissions"][0].mode == "deny"
    assert "/agent-service/.env" in captured["permissions"][0].paths
    assert [tool.name for tool in captured["tools"]] == [
        "query_candidate_documents",
        "retrieve_document_chunks",
        "save_ops_plan",
    ]


def test_deep_ops_state_keeps_existing_channels():
    annotations = deep_ops.DeepOpsState.__annotations__

    assert "additional_info" in annotations
    assert "trace_info" in annotations


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _FakeAsyncClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def post(self, *args, **kwargs):
        if self.error is not None:
            raise self.error
        return _FakeResponse(self.payload)


def test_search_5g_web_returns_url_and_web_ref(monkeypatch):
    payload = {
        "results": [
            {
                "title": "储能安全",
                "url": "https://example.com/storage",
                "snippet": "网页摘要",
            }
        ]
    }
    monkeypatch.setattr(
        tools.httpx,
        "AsyncClient",
        lambda **kwargs: _FakeAsyncClient(payload=payload),
    )

    result = json.loads(
        asyncio.run(tools.search_5g_web.ainvoke({"query": "储能", "top_k": 3}))
    )

    assert result["results"][0]["url"] == "https://example.com/storage"
    assert result["results"][0]["ref"].startswith("web-")


def test_search_5g_web_returns_error_when_offline(monkeypatch):
    monkeypatch.setattr(
        tools.httpx,
        "AsyncClient",
        lambda **kwargs: _FakeAsyncClient(error=RuntimeError("offline")),
    )

    result = json.loads(
        asyncio.run(tools.search_5g_web.ainvoke({"query": "储能", "top_k": 3}))
    )

    assert "error" in result


class _FakeRetriever:
    async def retrieve_assembled(self, query, k, doc_id, ref_prefix="ref"):
        sources = {
            "ref-a-001": {
                "source": "[ref-a-001] 文档 1",
                "doc_id": 1,
                "doc_name": "battery.md",
                "section_path": ["第一章"],
                "content": "库内正文。" * 30,
                "truncated": False,
            }
        }
        return AssemblyResult(
            text=json.dumps(sources, ensure_ascii=False),
            sources=sources,
            tokens=100,
            budget=1000,
            included_ids=["1"],
            truncated_ids=[],
        )


class _FakeRuntime:
    retriever = _FakeRetriever()


def test_retrieval_tool_still_emits_additional_info(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "app.rag.runtime.get_rag",
        lambda: _FakeRuntime(),
    )
    monkeypatch.setattr(
        tools,
        "get_stream_writer",
        lambda: calls.append,
    )

    asyncio.run(tools.retrieve_document_chunks.ainvoke({"query": "液位", "k": 5}))

    assert calls
    assert calls[0]["type"] == "additional_info"
    assert calls[0]["data"]


def test_todo_middleware_exposes_write_todos():
    middleware = TodoListMiddleware()

    assert "write_todos" in {tool.name for tool in middleware.tools}


def test_large_tool_result_is_offloaded_to_filesystem(tmp_path):
    backend = FilesystemBackend(root_dir=tmp_path, virtual_mode=True)
    content = "x" * (NUM_CHARS_PER_TOKEN * 20000 + 100)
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
    assert "large_tool_results" in replacement.content
    stored = tmp_path / "large_tool_results" / "call-1"
    assert stored.exists()
    assert stored.read_text(encoding="utf-8") == content


def _plan() -> OpsPlanCreate:
    return OpsPlanCreate(
        plan_name="测试方案",
        items=[
            OpsPlanItemCreate(
                doc_id=1,
                doc_name="battery.md",
                doc_type="manual",
            )
        ],
    )


def test_explicit_save_request_detection():
    def runtime(*messages):
        return SimpleNamespace(state={"messages": list(messages)})

    assert not tools._explicit_save_request(
        runtime(HumanMessage(content="请制定一份本周处置方案"))
    )
    assert tools._explicit_save_request(
        runtime(HumanMessage(content="保存为本周运维方案"))
    )
    assert tools._explicit_save_request(
        runtime(
            AIMessage(content="需要我把它保存为本周方案吗？"),
            HumanMessage(content="可以"),
        )
    )


def test_save_ops_plan_does_not_interrupt_without_save_request(monkeypatch):
    def fail_interrupt(_payload):
        raise AssertionError("用户未要求保存时不应中断")

    monkeypatch.setattr(tools, "interrupt", fail_interrupt)
    runtime = SimpleNamespace(
        context=SimpleNamespace(user_id=1),
        config={"configurable": {"thread_id": "thread-1"}},
        state={
            "messages": [
                HumanMessage(content="请制定一份本周分阶段处置方案"),
            ]
        },
    )

    result = asyncio.run(tools.save_ops_plan.coroutine(_plan(), runtime))

    assert "尚未明确要求保存" in result["message"]


def test_save_ops_plan_interrupt_reject(monkeypatch):
    captured = {}

    def fake_interrupt(payload):
        captured.update(payload)
        return {"action": "reject", "reject_reason": "不需要"}

    monkeypatch.setattr(tools, "interrupt", fake_interrupt)
    runtime = SimpleNamespace(
        context=SimpleNamespace(user_id=1),
        config={"configurable": {"thread_id": "thread-1"}},
    )

    result = asyncio.run(tools.save_ops_plan.coroutine(_plan(), runtime))

    assert captured["action"] == ["approve", "edit", "reject"]
    assert captured["kind"] == "plan"
    assert captured["allow_edit"] is True
    assert "plan" in captured
    assert "用户取消保存运维方案" in result["message"]


def test_save_ops_plan_interrupt_approve(monkeypatch):
    monkeypatch.setattr(
        tools,
        "interrupt",
        lambda payload: {"action": "approve"},
    )

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

    class _Service:
        def __init__(self, session):
            self.session = session

        async def create_plan(self, user_id, data, *, idempotency_key=None):
            return uuid4()

    monkeypatch.setattr(tools, "AsyncSessionFactory", lambda: _Session())
    monkeypatch.setattr(tools, "OpsPlanService", _Service)
    runtime = SimpleNamespace(
        context=SimpleNamespace(user_id=1),
        config={"configurable": {"thread_id": "thread-1"}},
    )

    result = asyncio.run(tools.save_ops_plan.coroutine(_plan(), runtime))

    assert result["message"] == "运维方案保存成功"
    assert UUID(result["plan_id"])


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False


def _edited_plan(doc_id: int = 1, plan_name: str = "编辑后的方案") -> dict:
    return {
        "plan_name": plan_name,
        "scenario": "电池簇压差",
        "items": [
            {
                "doc_id": doc_id,
                "doc_name": "battery.md",
                "doc_type": "manual",
            }
        ],
    }


def test_save_ops_plan_edit_saves_validated_plan(monkeypatch):
    saved = []

    monkeypatch.setattr(
        tools,
        "interrupt",
        lambda payload: {"action": "edit", "plan": _edited_plan()},
    )

    class _DocumentService:
        def __init__(self, session):
            self.session = session

        async def get_document(self, doc_id):
            return SimpleNamespace(id=doc_id)

    class _Service:
        def __init__(self, session):
            self.session = session

        async def create_plan(self, user_id, data, *, idempotency_key=None):
            saved.append((user_id, data))
            return uuid4()

    monkeypatch.setattr(tools, "AsyncSessionFactory", lambda: _Session())
    monkeypatch.setattr(tools, "DocumentService", _DocumentService)
    monkeypatch.setattr(tools, "OpsPlanService", _Service)
    runtime = SimpleNamespace(
        context=SimpleNamespace(user_id=1),
        config={"configurable": {"thread_id": "thread-1"}},
    )

    result = asyncio.run(tools.save_ops_plan.coroutine(_plan(), runtime))

    assert result["message"] == "运维方案保存成功"
    assert saved[0][0] == 1
    assert saved[0][1].plan_name == "编辑后的方案"


def test_save_ops_plan_edit_invalid_shape_does_not_save(monkeypatch):
    monkeypatch.setattr(
        tools,
        "interrupt",
        lambda payload: {"action": "edit", "plan": {"plan_name": "缺 items"}},
    )
    monkeypatch.setattr(
        tools,
        "AsyncSessionFactory",
        lambda: (_ for _ in ()).throw(AssertionError("不应打开数据库会话")),
    )
    runtime = SimpleNamespace(
        context=SimpleNamespace(user_id=1),
        config={"configurable": {"thread_id": "thread-1"}},
    )

    result = asyncio.run(tools.save_ops_plan.coroutine(_plan(), runtime))

    assert "格式错误" in result["message"]


def test_save_ops_plan_edit_missing_doc_does_not_save(monkeypatch):
    saved = []

    monkeypatch.setattr(
        tools,
        "interrupt",
        lambda payload: {"action": "edit", "plan": _edited_plan(doc_id=999)},
    )

    class _DocumentService:
        def __init__(self, session):
            self.session = session

        async def get_document(self, doc_id):
            return None

    class _Service:
        def __init__(self, session):
            self.session = session

        async def create_plan(self, user_id, data, *, idempotency_key=None):
            saved.append(data)
            return uuid4()

    monkeypatch.setattr(tools, "AsyncSessionFactory", lambda: _Session())
    monkeypatch.setattr(tools, "DocumentService", _DocumentService)
    monkeypatch.setattr(tools, "OpsPlanService", _Service)
    runtime = SimpleNamespace(
        context=SimpleNamespace(user_id=1),
        config={"configurable": {"thread_id": "thread-1"}},
    )

    result = asyncio.run(tools.save_ops_plan.coroutine(_plan(), runtime))

    assert "文档不存在" in result["message"]
    assert saved == []


def test_save_ops_plan_non_dict_decision_is_rejected(monkeypatch):
    monkeypatch.setattr(tools, "interrupt", lambda payload: "approve")
    runtime = SimpleNamespace(
        context=SimpleNamespace(user_id=1),
        config={"configurable": {"thread_id": "thread-1"}},
    )

    result = asyncio.run(tools.save_ops_plan.coroutine(_plan(), runtime))

    assert "恢复值格式错误" in result["message"]


class _FakeResumeStream:
    def __aiter__(self):
        async def generate():
            if False:
                yield None

        return generate()

    async def interrupts(self):
        return [
            SimpleNamespace(
                id="interrupt-1",
                value={
                    "kind": "plan",
                    "plan": {"plan_name": "测试"},
                    "confirm_info": "是否保存？",
                    "action": ["approve", "edit", "reject"],
                    "allow_edit": True,
                },
            )
        ]


class _ResumeAgent:
    def __init__(self):
        self.input = None

    async def astream_events(self, input_value, *args, **kwargs):
        self.input = input_value
        return _FakeResumeStream()

    async def aget_state(self, config):
        return None

    async def aupdate_state(self, config, update):
        return None


class _FakeRepository:
    async def find_owned(self, thread_id, user_id):
        return object()


def test_chat_forwards_interrupt_and_resume_decision():
    agent = _ResumeAgent()
    service_obj = service.ChatService(object(), agent)
    service_obj.repository = _FakeRepository()
    decision = {"interrupt-1": {"action": "approve"}}
    request = ChatRequest(thread_id=uuid4(), decision=decision)
    preflight = service.ChatPreflight(
        config={"configurable": {"thread_id": str(request.thread_id)}},
        resume=decision,
        snapshot=None,
        pending_interrupts={"interrupt-1": {"kind": "plan"}},
    )

    async def collect():
        return [
            event
            async for event in service_obj.stream_chat(1, request, preflight)
        ]

    events = asyncio.run(collect())

    assert isinstance(agent.input, Command)
    assert agent.input.resume == decision
    interrupt_events = [
        event for event in events if event.event == "interrupt"
    ]
    assert len(interrupt_events) == 1
    assert interrupt_events[0].data["id"] == "interrupt-1"
    assert interrupt_events[0].data["value"]["kind"] == "plan"


class _InterruptWithTraceStream:
    def __aiter__(self):
        async def generate():
            yield {
                "method": "messages",
                "params": {
                    "data": [AIMessage(content="方案已生成", id="msg-1")],
                },
            }
            yield {
                "method": "custom",
                "params": {
                    "data": {
                        "type": "trace",
                        "data": {
                            "id": "trace-1",
                            "kind": "tool",
                            "title": "保存处置方案",
                            "status": "running",
                            "toolName": "save_ops_plan",
                        },
                    }
                },
            }

        return generate()

    async def interrupts(self):
        return [SimpleNamespace(id="interrupt-1", value={"kind": "plan"})]


class _InterruptWithTraceAgent:
    def __init__(self):
        self.updates = []

    async def astream_events(self, input_value, *args, **kwargs):
        return _InterruptWithTraceStream()

    async def aupdate_state(self, config, update):
        self.updates.append(update)


def test_chat_does_not_write_state_after_interrupt():
    agent = _InterruptWithTraceAgent()
    service_obj = service.ChatService(object(), agent)
    service_obj.repository = _FakeRepository()
    request = ChatRequest(thread_id=uuid4(), message="保存为本周运维方案")
    preflight = service.ChatPreflight(
        config={"configurable": {"thread_id": str(request.thread_id)}},
        resume=None,
        snapshot=None,
        pending_interrupts={"interrupt-1": {"kind": "plan"}},
    )

    async def collect():
        return [
            event
            async for event in service_obj.stream_chat(1, request, preflight)
        ]

    events = asyncio.run(collect())

    assert [event.event for event in events].count("interrupt") == 1
    assert agent.updates == []
