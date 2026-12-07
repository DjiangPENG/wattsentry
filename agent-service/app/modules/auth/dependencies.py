from fastapi import HTTPException, Request, status

from app.infra.database import AsyncSessionFactory

from .models import User
from .repository import UserRepository
from .security import SESSION_COOKIE, decode_access_token


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="登录已失效，请重新登录",
        headers={"WWW-Authenticate": "Cookie"},
    )


async def get_current_user(request: Request) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise _unauthorized()

    try:
        user_id, token_version = decode_access_token(token)
    except Exception:
        raise _unauthorized()

    # 使用独立短会话，避免与业务 Service 的事务共用同一个 Session
    async with AsyncSessionFactory() as session:
        user = await UserRepository(session).get_by_id(user_id)

    if (
        user is None
        or user.status != "active"
        or token_version != (user.token_version or 0)
    ):
        raise _unauthorized()
    return user
