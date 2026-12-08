from sqlalchemy.ext.asyncio import AsyncSession

from .repository import ChatThreadRepository
from .models import ChatThread
from uuid import UUID
from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from langgraph.graph.state import CompiledStateGraph
from langchain_core.messages import AIMessage, HumanMessage

from app.modules.chat_thread.schemas import (
    ChatHistoryResponse,
    ChatMessageResponse,
)


def _merge_assistant_reply(
    previous: ChatMessageResponse,
    continuation: ChatMessageResponse,
) -> ChatMessageResponse:
    """把续写片段合并回被停止的那条回答，并按出现顺序重新编号来源。"""
    sources = dict(previous.additional_info or {})
    next_number = max(
        (
            int(item.get("number") or 0)
            for item in sources.values()
            if isinstance(item, dict)
        ),
        default=0,
    )
    for key, item in (continuation.additional_info or {}).items():
        next_number += 1
        if isinstance(item, dict):
            sources[key] = {**item, "number": next_number}
        else:
            sources[key] = item
    trace = [*(previous.trace or []), *(continuation.trace or [])]
    return ChatMessageResponse(
        role="assistant",
        content=previous.content + continuation.content,
        additional_info=sources or None,
        trace=trace or None,
    )


class ChatThreadService:

    def __init__(self, session: AsyncSession, agent: CompiledStateGraph,):
        self.session = session
        self.repository = ChatThreadRepository(session)
        self.agent = agent  # 编译后的 LangGraph 图，可读取/写入会话状态

    async def add(self, user_id: int , title: str):
        # 用上下文管理，开启事务，运行完成，自动commit，出现异常，自动rollback
        async with self.session.begin():
            # 创建对象，对象 映射 到数据库 一条数据
            chat_thread = ChatThread(user_id = user_id, title = title)
            # 新增对象，就是插入一条数据
            await self.repository.add(chat_thread)

            return chat_thread

    async def list_by_user(self, user_id: int) -> list[ChatThread]:
        return await self.repository.list_by_user(user_id)

    async def rename(
            self,
            thread_id: UUID,
            user_id: int,
            title: str
    ) -> ChatThread:
        async with self.session.begin():
            # 1.根据thread_id和user_id查询，判断是否匹配
            thread = await self.repository.find_owned(thread_id, user_id)
            if thread is None:
                # 为None，说明不存在，或者不属于当前用户，抛出异常
                # raise: 就是指扔出去一个异常，代码会立刻终止，结束运行，把异常扔给调用者
                raise ChatThreadNotFoundError

            # 2.查询后直接修改字段，触发数据库更新
            thread.title = title

            # 3.刷新数据，重新从数据库中查出最新值
            await self.session.flush()
            await self.session.refresh(thread)

        return thread

    async def delete(
            self,
            thread_id: UUID,
            user_id: int,
    ) -> None:
        # async with 开启一个事务：块内全部成功才提交，抛异常则自动回滚
        async with self.session.begin():
            # 1.校验会话归属
            thread = await self.repository.find_owned(thread_id, user_id)
            if thread is None:
                # 找不到或不属于当前用户，抛业务异常，由全局异常处理器返回 400
                raise ChatThreadNotFoundError
            # 2.删除checkpointer中的会话状态
            await self.agent.checkpointer.adelete_thread(str(thread_id))
            # 3.删除会话元数据
            await self.repository.delete(thread)

    async def get_chat_history(
        self,
        thread_id: UUID,
        user_id: int,
    ) -> ChatHistoryResponse:
        # 1.校验会话归属
        thread = await self.repository.find_owned(thread_id, user_id)
        if thread is None:
            raise ChatThreadNotFoundError

        # 2.读取Agent最新状态
        config = {"configurable": {"thread_id": str(thread_id)}}
        snapshot = await self.agent.aget_state(config)

        # 3.读取additional_info与思考过程
        additional_infos = snapshot.values.get("additional_info", {})
        trace_infos = snapshot.values.get("trace_info", {})

        # 4.处理消息历史
        messages: list[ChatMessageResponse] = []
        continuation_pending = False
        for message in snapshot.values.get("messages", []):
            # 4.1.只保留用户消息和AI消息；续写指令是内部消息，直接跳过
            if isinstance(message, HumanMessage):
                if message.additional_kwargs.get("continuation"):
                    continuation_pending = True
                    continue
                role = "user"
            elif isinstance(message, AIMessage):
                role = "assistant"
            else:
                continue

            if not message.text:
                continue

            # 4.2.组装信息
            entry = ChatMessageResponse(
                role=role,
                content=message.text,
                additional_info=additional_infos.get(message.id),
                trace=trace_infos.get(message.id),
            )
            # 4.3.续写片段合并回被停止的那条回答
            if (
                continuation_pending
                and role == "assistant"
                and messages
                and messages[-1].role == "assistant"
            ):
                messages[-1] = _merge_assistant_reply(messages[-1], entry)
            else:
                messages.append(entry)
            continuation_pending = False

        # 5.处理interrupt：快照与各任务的都要收，按 id 去重
        interrupt_items = []
        seen_ids = set()

        def collect(items):
            for item in items or []:
                if item.id in seen_ids:
                    continue
                seen_ids.add(item.id)
                interrupt_items.append({"id": item.id, "value": item.value})

        collect(getattr(snapshot, "interrupts", None))
        for task in getattr(snapshot, "tasks", None) or []:
            collect(getattr(task, "interrupts", None))

        return ChatHistoryResponse(
            thread_id=thread_id,
            messages=messages,
            interrupt=interrupt_items or None,
        )