from __future__ import annotations

from uuid import UUID


class ThreadLockRegistry:
    """进程内会话锁：同一 thread_id 同时只允许一个聊天请求。

    只适用于单事件循环进程；多实例部署需要替换为数据库或 Redis 锁。
    """

    def __init__(self) -> None:
        self._active: set[UUID] = set()

    def try_enter(self, thread_id: UUID) -> bool:
        # 单事件循环内没有 await 间隙，check 与 add 天然原子
        if thread_id in self._active:
            return False
        self._active.add(thread_id)
        return True

    def exit(self, thread_id: UUID) -> None:
        self._active.discard(thread_id)


thread_locks = ThreadLockRegistry()


__all__ = ["ThreadLockRegistry", "thread_locks"]
