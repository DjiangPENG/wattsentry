from sqlalchemy.ext.asyncio import AsyncSession
from .models import ChatThread
from sqlalchemy import select
from uuid import UUID

class ChatThreadRepository:
    # Repository 层只做数据库读写，不掺业务判断

    def __init__(self, session:AsyncSession):
        self.session = session

    async def add(self, chat_thread: ChatThread):
        # add 只是把对象放进会话（待提交），真正的 INSERT 在 commit 时发生
        self.session.add(chat_thread)

    async def list_by_user(self, user_id: int) -> list[ChatThread]:
        # 查询当前用户的会话：按最近更新倒序，其次按创建时间倒序
        result = await self.session.scalars(
            select(ChatThread)
            .where(ChatThread.user_id == user_id)  # 只查自己的会话
            .order_by(
                ChatThread.updated_at.desc(),
                ChatThread.created_at.desc(),
            )
        )
        return list(result.all())

    async def find_owned(
            self,
            thread_id: UUID,
            user_id: int,
    ) -> ChatThread | None:
        # 同时按 id 和 user_id 查：既能找到会话，也验证「这个会话属于当前用户」
        return await self.session.scalar(
            select(ChatThread).where(
                ChatThread.id == thread_id,
                ChatThread.user_id == user_id,
            )
        )

    async def delete(self, thread: ChatThread) -> None:
        await self.session.delete(thread)
