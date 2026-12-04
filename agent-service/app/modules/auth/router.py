from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infra.database import get_session

from .csrf import require_csrf
from .dependencies import get_current_user
from .models import User
from .rate_limit import client_ip, is_limited, record_hit, reset_hits
from .repository import UserRepository
from .schemas import (
    CsrfResponse,
    LoginRequest,
    RegisterRequest,
    UserResponse,
    to_user_response,
)
from .security import (
    create_access_token,
    hash_password,
    new_csrf_token,
    set_csrf_cookie,
    set_session_cookie,
    clear_auth_cookies,
    verify_password,
)

router = APIRouter(
    prefix="/api/v1/auth",
    tags=["认证"],
    dependencies=[Depends(require_csrf)],
)


def _rate_limit_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="操作过于频繁，请稍后再试",
    )


@router.get("/csrf", response_model=CsrfResponse)
async def issue_csrf(response: Response) -> CsrfResponse:
    token = new_csrf_token()
    set_csrf_cookie(response, token)
    return CsrfResponse(csrf_token=token)


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    ip = client_ip(request)
    register_key = f"register:{ip}"
    window = settings.auth.registration_rate_window_minutes * 60
    if is_limited(register_key, settings.auth.registration_rate_limit, window):
        raise _rate_limit_error()
    record_hit(register_key, window)

    if settings.auth.registration_invite_code:
        if payload.invite_code != settings.auth.registration_invite_code:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="邀请码不正确",
            )

    now = datetime.now(timezone.utc)
    user = User(
        username=payload.username,
        email=payload.email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        role="user",
        status="active",
        last_login_at=now,
    )

    try:
        async with session.begin():
            repository = UserRepository(session)
            if await repository.get_by_username(payload.username):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="用户名已被占用",
                )
            if await repository.get_by_email(payload.email):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="邮箱已被占用",
                )
            await repository.add(user)
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="用户名或邮箱已被占用",
        )

    set_session_cookie(response, create_access_token(user.id))
    set_csrf_cookie(response, new_csrf_token())
    return to_user_response(user)


@router.post("/login", response_model=UserResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    ip = client_ip(request)
    login_key = f"login:{ip}:{payload.username.lower()}"
    window = settings.auth.login_failure_window_minutes * 60
    if is_limited(login_key, settings.auth.login_failure_limit, window):
        raise _rate_limit_error()

    async with session.begin():
        repository = UserRepository(session)
        user = await repository.get_by_username(payload.username)
        if (
            user is None
            or user.status != "active"
            or not verify_password(payload.password, user.password_hash)
        ):
            record_hit(login_key, window)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="用户名或密码错误",
            )
        user.last_login_at = datetime.now(timezone.utc)

    reset_hits(login_key)
    set_session_cookie(response, create_access_token(user.id))
    set_csrf_cookie(response, new_csrf_token())
    return to_user_response(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout() -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response)
    return response


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(get_current_user)) -> UserResponse:
    return to_user_response(user)
