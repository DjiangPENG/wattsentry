import asyncio
import operator
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict):
    vals: Annotated[list[str], operator.add]


def node_a(_state):
    answer = interrupt({"kind": "demo", "question": "question_a"})
    return {"vals": [f"a:{answer['answer']}"]}


def node_b(_state):
    answer = interrupt({"kind": "demo", "question": "question_b"})
    return {"vals": [f"b:{answer['answer']}"]}


def build_graph():
    return (
        StateGraph(State)
        .add_node("a", node_a)
        .add_node("b", node_b)
        .add_edge(START, "a")
        .add_edge(START, "b")
        .add_edge("a", END)
        .add_edge("b", END)
        .compile(checkpointer=InMemorySaver())
    )


def test_parallel_interrupts_resume_independently():
    graph = build_graph()
    config = {"configurable": {"thread_id": "parallel-demo"}}

    async def run():
        stream = await graph.astream_events({"vals": []}, config, version="v3")
        interrupts = await stream.interrupts()
        assert len(interrupts) == 2
        assert {item.value["question"] for item in interrupts} == {
            "question_a",
            "question_b",
        }
        first, second = interrupts
        assert first.id != second.id

        first_resume = {
            first.id: {"answer": f"answer for {first.value['question']}"}
        }
        stream = await graph.astream_events(
            Command(resume=first_resume),
            config,
            version="v3",
        )
        remaining = await stream.interrupts()
        assert len(remaining) == 1
        assert remaining[0].id == second.id

        second_resume = {
            remaining[0].id: {
                "answer": f"answer for {remaining[0].value['question']}"
            }
        }
        stream = await graph.astream_events(
            Command(resume=second_resume),
            config,
            version="v3",
        )
        assert await stream.interrupts() == []

        state = await graph.aget_state(config)
        assert sorted(state.values["vals"]) == [
            "a:answer for question_a",
            "b:answer for question_b",
        ]

    asyncio.run(run())
