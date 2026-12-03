from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import current_request_id

HTTP_STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "UNPROCESSABLE_ENTITY",
    429: "RATE_LIMITED",
    500: "INTERNAL_ERROR",
    503: "SERVICE_UNAVAILABLE",
}

HTTP_STATUS_MESSAGES: dict[int, str] = {
    400: "请求参数有误",
    401: "登录已失效，请重新登录",
    403: "没有权限执行该操作",
    404: "请求的资源不存在",
    405: "请求方法不被允许",
    409: "资源冲突",
    422: "请求参数校验失败",
    429: "操作过于频繁，请稍后再试",
    500: "服务器内部错误",
    503: "服务暂时不可用",
}


def status_code_to_error_code(status_code: int) -> str:
    return HTTP_STATUS_CODES.get(status_code, f"HTTP_{status_code}")


def status_code_to_message(status_code: int) -> str:
    return HTTP_STATUS_MESSAGES.get(status_code, "请求失败")


def error_envelope(code: str, message: str, details: Any = None) -> dict[str, Any]:
    envelope: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": current_request_id() or "",
    }
    if details is not None:
        envelope["details"] = details
    return envelope


class ApplicationError(Exception):
    """应用业务异常基类"""

    # 子类只需要覆盖这些属性，就能定义一种新的业务异常
    status_code: int = 500                # 默认状态码
    code: str = "APPLICATION_ERROR"       # 默认异常code
    message: str = "服务器内部错误"        # 默认异常提示
    details: Any = None                   # 可选的附加错误信息


def application_error_handler(
    request: Request,
    exc: ApplicationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_envelope(
            exc.code,
            exc.message,
            jsonable_encoder(exc.details) if exc.details is not None else None,
        ),
    )


def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=error_envelope(
            "VALIDATION_ERROR",
            "请求参数校验失败",
            jsonable_encoder(exc.errors()),
        ),
    )


def http_exception_handler(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    if isinstance(exc.detail, str):
        message = exc.detail or status_code_to_message(exc.status_code)
        details = None
    else:
        message = status_code_to_message(exc.status_code)
        details = jsonable_encoder(exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_envelope(
            status_code_to_error_code(exc.status_code),
            message,
            details,
        ),
        headers=exc.headers,
    )
