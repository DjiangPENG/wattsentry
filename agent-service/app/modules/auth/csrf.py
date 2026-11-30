from fastapi import HTTPException, Request, status

from app.core.config import settings

from .security import CSRF_COOKIE, csrf_matches

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def require_csrf(request: Request) -> None:
    """对状态变更请求校验 CSRF 双提交 Cookie 与 Origin。"""
    if request.method in _SAFE_METHODS:
        return

    origin = request.headers.get("origin")
    allowed = {
        value.lower().rstrip("/")
        for value in settings.auth.allowed_origin_list
    }
    if origin and allowed and origin.lower().rstrip("/") not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="非法请求来源",
        )

    if not csrf_matches(
        request.cookies.get(CSRF_COOKIE),
        request.headers.get("x-csrf-token"),
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF 校验失败，请刷新页面后重试",
        )
