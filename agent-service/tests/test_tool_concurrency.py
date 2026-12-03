import asyncio

from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

import app.agents.tools as tools
import app.rag.runtime as runtime_module
from app.rag.assembly import AssemblyResult


class _FakeRetriever:
    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0

    async def retrieve_assembled(self, *args, **kwargs):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.02)
            return AssemblyResult(
                text="{}",
                sources={},
                tokens=0,
                budget=0,
                included_ids=[],
                truncated_ids=[],
            )
        finally:
            self.active -= 1


class _FakeRuntime:
    def __init__(self, retriever: _FakeRetriever) -> None:
        self.retriever = retriever


def test_retrieval_tool_calls_run_concurrently(monkeypatch):
    fake_retriever = _FakeRetriever()
    monkeypatch.setattr(
        runtime_module,
        "get_rag",
        lambda: _FakeRuntime(fake_retriever),
    )
    monkeypatch.setattr(tools, "get_stream_writer", lambda: (lambda payload: None))

    async def run():
        return await asyncio.gather(
            tools.retrieve_document_chunks.ainvoke({"query": "冷却液", "k": 5}),
            tools.retrieve_document_chunks.ainvoke({"query": "风扇", "k": 5}),
        )

    asyncio.run(run())

    assert fake_retriever.max_active >= 2


def test_tool_node_runs_multiple_tool_calls_concurrently():
    state = {"active": 0, "max_active": 0}

    @tool
    async def fake_retrieve(query: str) -> str:
        """并发测试工具。"""
        state["active"] += 1
        state["max_active"] = max(state["max_active"], state["active"])
        try:
            await asyncio.sleep(0.02)
            return query
        finally:
            state["active"] -= 1

    builder = StateGraph(MessagesState)
    builder.add_node("tools", ToolNode([fake_retrieve]))
    builder.add_edge(START, "tools")
    builder.add_edge("tools", END)
    graph = builder.compile()

    message = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "fake_retrieve",
                "args": {"query": "a"},
                "id": "call-1",
                "type": "tool_call",
            },
            {
                "name": "fake_retrieve",
                "args": {"query": "b"},
                "id": "call-2",
                "type": "tool_call",
            },
        ],
    )

    asyncio.run(graph.ainvoke({"messages": [message]}))

    assert state["max_active"] >= 2
