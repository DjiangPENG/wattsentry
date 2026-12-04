from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status

from app.core.config import settings

from .security import CSRF_COOKIE, csrf_matches

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def _request_hostname(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    raw = forwarded or request.headers.get("host", "")
    return (urlsplit(f"//{raw}").hostname or "").lower()


def _origin_allowed(request: Request, origin: str) -> bool:
    # 白名单为空时不校验 Origin（仅本地开发）；白名单之外的跨站来源一律拒绝。
    # 与请求 Host 同源时放行，这样公网 IP、内网 IP、域名访问都无需逐个加白名单。
    allowed = {
        value.lower().rstrip("/")
        for value in settings.auth.allowed_origin_list
    }
    if not allowed:
        return True
    if origin.lower().rstrip("/") in allowed:
        return True
    origin_host = (urlsplit(origin).hostname or "").lower()
    return bool(origin_host) and origin_host == _request_hostname(request)


def require_csrf(request: Request) -> None:
    """对状态变更请求校验 CSRF 双提交 Cookie 与 Origin。"""
    if request.method in _SAFE_METHODS:
        return

    origin = request.headers.get("origin")
    if origin and not _origin_allowed(request, origin):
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
