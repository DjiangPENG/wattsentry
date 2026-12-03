from __future__ import annotations

import re
from uuid import uuid4

import structlog
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import get_logger

REQUEST_ID_HEADER = b"x-request-id"
REQUEST_ID_STATE_KEY = "request_id"

INTERNAL_ERROR_CODE = "INTERNAL_ERROR"
INTERNAL_ERROR_MESSAGE = "服务器内部错误"

# 只接受单行、长度受限的标识，避免客户端用换行等字符污染日志
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")

logger = get_logger(__name__)


def resolve_request_id(scope: Scope) -> str:
    for name, value in scope.get("headers", []):
        if name.lower() != REQUEST_ID_HEADER:
            continue
        candidate = value.decode("latin-1")
        if _VALID_REQUEST_ID.fullmatch(candidate):
            return candidate
        break
    return uuid4().hex


def current_request_id() -> str | None:
    return structlog.contextvars.get_contextvars().get(REQUEST_ID_STATE_KEY)


class RequestContextMiddleware:
    """为每个 HTTP 请求绑定 request_id，并兜底未处理异常。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = resolve_request_id(scope)
        state = scope.get("state")
        if state is None:
            state = {}
            scope["state"] = state
        state[REQUEST_ID_STATE_KEY] = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)

        response_started = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                MutableHeaders(scope=message)["X-Request-Id"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            if response_started:
                logger.exception("请求处理在响应开始后失败")
                raise
            logger.exception("请求处理发生未捕获异常")
            response = JSONResponse(
                status_code=500,
                content={
                    "code": INTERNAL_ERROR_CODE,
                    "message": INTERNAL_ERROR_MESSAGE,
                    "request_id": request_id,
                },
            )
            await response(scope, receive, send_with_request_id)
        finally:
            structlog.contextvars.clear_contextvars()
