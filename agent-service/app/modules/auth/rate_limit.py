import threading
import time
from collections import defaultdict, deque

from fastapi import Request

# 进程内滑动窗口限流：当前 uvicorn 单进程，满足局域网规模。
# 重启会清空，且不跨 worker 共享；扩容时需要改用 Redis 或反向代理限流。
_lock = threading.Lock()
_hits: dict[str, deque[float]] = defaultdict(deque)


def _prune(queue: deque[float], window_seconds: int) -> None:
    cutoff = time.monotonic() - window_seconds
    while queue and queue[0] <= cutoff:
        queue.popleft()


def is_limited(key: str, limit: int, window_seconds: int) -> bool:
    with _lock:
        queue = _hits.get(key)
        if not queue:
            return False
        _prune(queue, window_seconds)
        return len(queue) >= limit


def record_hit(key: str, window_seconds: int) -> None:
    with _lock:
        queue = _hits.setdefault(key, deque())
        _prune(queue, window_seconds)
        queue.append(time.monotonic())


def reset_hits(key: str) -> None:
    with _lock:
        _hits.pop(key, None)


def client_ip(request: Request) -> str:
    # nginx 会写入 X-Forwarded-For；取第一个客户端地址
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
