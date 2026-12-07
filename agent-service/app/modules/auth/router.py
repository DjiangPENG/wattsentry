from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infra.database import get_session
from app.infra.email import EmailMessage, EmailService, get_email_service

from .csrf import require_csrf
from .dependencies import get_current_user
from .models import User
from .rate_limit import client_ip, is_limited, record_hit, reset_hits
from .repository import UserRepository
from .schemas import (
    CsrfResponse,
    EmailVerificationConfirmRequest,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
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
from .token_repository import (
    PURPOSE_RESET_PASSWORD,
    PURPOSE_VERIFY_EMAIL,
    EmailTokenRepository,
    get_email_token_repository,
    hash_token,
)

router = APIRouter(
    prefix="/api/v1/auth",
    tags=["认证"],
    dependencies=[Depends(require_csrf)],
)


def _rate_limit_error(retry_after: int | None = None, detail: str | None = None) -> HTTPException:
    headers = {"Retry-After": str(retry_after)} if retry_after else None
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=detail or "操作过于频繁，请稍后再试",
        headers=headers,
    )


def _app_link(path: str, token: str) -> str:
    base = settings.email.app_base_url.rstrip("/")
    return f"{base}{path}#token={token}"


def _verification_message(email: str, token: str) -> EmailMessage:
    return EmailMessage(
        to=email,
        subject="验证你的 WattSentry 邮箱",
        template_id=settings.email.tencent_template_verify,
        variables={"token": token},
        link=_app_link("/verify-email", token),
        purpose=PURPOSE_VERIFY_EMAIL,
    )


def _reset_message(email: str, token: str) -> EmailMessage:
    return EmailMessage(
        to=email,
        subject="重置你的 WattSentry 密码",
        template_id=settings.email.tencent_template_reset,
        variables={"token": token},
        link=_app_link("/reset-password", token),
        purpose=PURPOSE_RESET_PASSWORD,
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
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    token_repository: EmailTokenRepository = Depends(get_email_token_repository),
    email_service: EmailService = Depends(get_email_service),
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
            verification_token = await token_repository.issue(
                user.id,
                PURPOSE_VERIFY_EMAIL,
                settings.email.verify_ttl_minutes,
            )
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="用户名或邮箱已被占用",
        )

    # 邮件发送失败不回滚账号创建
    background_tasks.add_task(
        email_service.send_with_retry,
        _verification_message(user.email, verification_token),
    )
    set_session_cookie(response, create_access_token(user.id, user.token_version or 0))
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
    set_session_cookie(response, create_access_token(user.id, user.token_version or 0))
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


@router.post("/email/verification/send", status_code=status.HTTP_204_NO_CONTENT)
async def send_email_verification(
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    token_repository: EmailTokenRepository = Depends(get_email_token_repository),
    email_service: EmailService = Depends(get_email_service),
) -> Response:
    if user.email_verified_at is not None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    key = f"verify_email:{user.id}"
    window = settings.auth.email_verification_interval_seconds
    if is_limited(key, 1, window):
        raise _rate_limit_error(
            retry_after=window,
            detail=f"验证邮件发送过于频繁，请 {window // 60} 分钟后再试",
        )
    record_hit(key, window)

    async with session.begin():
        raw_token = await token_repository.issue(
            user.id,
            PURPOSE_VERIFY_EMAIL,
            settings.email.verify_ttl_minutes,
        )

    background_tasks.add_task(
        email_service.send_with_retry,
        _verification_message(user.email, raw_token),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/email/verification/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_email_verification(
    payload: EmailVerificationConfirmRequest,
    session: AsyncSession = Depends(get_session),
    token_repository: EmailTokenRepository = Depends(get_email_token_repository),
) -> Response:
    async with session.begin():
        user_id = await token_repository.consume(PURPOSE_VERIFY_EMAIL, payload.token)
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="验证链接无效或已过期",
            )
        user = await UserRepository(session).get_by_id(user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="验证链接无效或已过期",
            )
        user.email_verified_at = datetime.now(timezone.utc)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/password/reset/request", status_code=status.HTTP_204_NO_CONTENT)
async def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    token_repository: EmailTokenRepository = Depends(get_email_token_repository),
    email_service: EmailService = Depends(get_email_service),
) -> Response:
    ip = client_ip(request)
    window = settings.auth.password_reset_email_window_minutes * 60
    email_key = f"reset_email:{hash_token(payload.email)}"
    ip_key = f"reset_ip:{ip}"
    if is_limited(email_key, settings.auth.password_reset_email_limit, window) or is_limited(
        ip_key, settings.auth.password_reset_ip_limit, window
    ):
        raise _rate_limit_error()
    record_hit(email_key, window)
    record_hit(ip_key, window)

    reset_token: str | None = None
    target_email: str | None = None
    async with session.begin():
        user = await UserRepository(session).get_by_email(payload.email)
        if user is not None and user.status == "active":
            reset_token = await token_repository.issue(
                user.id,
                PURPOSE_RESET_PASSWORD,
                settings.email.reset_ttl_minutes,
            )
            target_email = user.email

    # 无论邮箱是否存在都返回相同响应，避免账号枚举
    if reset_token is not None and target_email is not None:
        background_tasks.add_task(
            email_service.send_with_retry,
            _reset_message(target_email, reset_token),
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/password/reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
    token_repository: EmailTokenRepository = Depends(get_email_token_repository),
) -> Response:
    async with session.begin():
        user_id = await token_repository.consume(PURPOSE_RESET_PASSWORD, payload.token)
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="重置链接无效或已过期",
            )
        user = await UserRepository(session).get_by_id(user_id)
        if user is None or user.status != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="重置链接无效或已过期",
            )
        user.password_hash = hash_password(payload.new_password)
        user.token_version = (user.token_version or 0) + 1

    clear_auth_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
