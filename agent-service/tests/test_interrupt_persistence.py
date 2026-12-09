import asyncio
import operator
from typing import Annotated, TypedDict
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.modules.chat_thread.service import ChatThreadService


class _Repository:
    async def find_owned(self, thread_id, user_id):
        return object()


class State(TypedDict):
    vals: Annotated[list[str], operator.add]


def _node(_state):
    answer = interrupt({"kind": "demo", "question": "q"})
    return {"vals": [answer["answer"]]}


def _build_graph():
    return (
        StateGraph(State)
        .add_node("n", _node)
        .add_edge(START, "n")
        .add_edge("n", END)
        .compile(checkpointer=InMemorySaver())
    )


def test_history_keeps_interrupt_id_before_and_after_resume():
    graph = _build_graph()
    thread_id = uuid4()
    config = {"configurable": {"thread_id": str(thread_id)}}

    async def run():
        stream = await graph.astream_events({"vals": []}, config, version="v3")
        interrupts = await stream.interrupts()
        assert len(interrupts) == 1
        interrupt_id = interrupts[0].id

        service = ChatThreadService(object(), graph)
        service.repository = _Repository()
        history = await service.get_chat_history(thread_id, 1)
        assert history.interrupt == [
            {"id": interrupt_id, "value": {"kind": "demo", "question": "q"}}
        ]

        stream = await graph.astream_events(
            Command(resume={interrupt_id: {"answer": "A"}}),
            config,
            version="v3",
        )
        assert await stream.interrupts() == []

        history = await service.get_chat_history(thread_id, 1)
        assert history.interrupt is None

    asyncio.run(run())
