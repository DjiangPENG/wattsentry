from __future__ import annotations

import math
import threading
import time
from collections import deque

PLAN_LIMITS = {"free": 10, "pro": 60}
WINDOW_SECONDS = 60.0


def plan_for_role(role: str | None) -> str:
    return "pro" if role in {"pro", "admin"} else "free"


class InMemoryRateLimiter:
    """按 key 的 60 秒滑动窗口限流器；状态只存在于当前进程。"""

    def __init__(self, window_seconds: float = WINDOW_SECONDS) -> None:
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            events = self._events.setdefault(key, deque())
            cutoff = now - self.window_seconds
            while events and events[0] <= cutoff:
                events.popleft()

            if limit <= 0:
                return False, max(1, math.ceil(self.window_seconds))

            if len(events) >= limit:
                retry_after = max(
                    1,
                    math.ceil(events[0] + self.window_seconds - now),
                )
                return False, retry_after

            events.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


rate_limiter = InMemoryRateLimiter()


def reset_rate_limiter() -> None:
    rate_limiter.reset()


__all__ = [
    "PLAN_LIMITS",
    "WINDOW_SECONDS",
    "InMemoryRateLimiter",
    "plan_for_role",
    "rate_limiter",
    "reset_rate_limiter",
]
