from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.auth.csrf import require_csrf
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.models import User
from app.modules.auth.schemas import UserResponse, to_user_response
from app.modules.auth.security import (
    create_access_token,
    hash_password,
    set_session_cookie,
    verify_password,
)

from .repository import ProfileRepository
from .schemas import (
    ChangePasswordRequest,
    ProfileResponse,
    ProfileStats,
    RecentThread,
    UpdateProfileRequest,
)

router = APIRouter(
    prefix="/api/v1/profile",
    tags=["个人中心"],
)


@router.get("", response_model=ProfileResponse)
async def get_profile(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ProfileResponse:
    repository = ProfileRepository(session)
    thread_count = await repository.count_threads(user.id)
    plan_count = await repository.count_plans(user.id)
    recent = await repository.recent_threads(user.id)

    return ProfileResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        displayName=user.display_name,
        role=user.role,
        createdAt=user.created_at,
        lastLoginAt=user.last_login_at,
        stats=ProfileStats(threadCount=thread_count, planCount=plan_count),
        recentThreads=[
            RecentThread(id=thread.id, title=thread.title, updatedAt=thread.updated_at)
            for thread in recent
        ],
    )


@router.patch("", response_model=UserResponse)
async def update_profile(
    payload: UpdateProfileRequest,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    require_csrf(request)
    try:
        async with session.begin():
            repository = ProfileRepository(session)
            current = await repository.get_by_id(user.id)
            if current is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="登录已失效，请重新登录",
                )
            if payload.email is not None and await repository.email_taken(
                payload.email, user.id
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="邮箱已被占用",
                )
            await repository.update_profile(
                current,
                display_name=payload.display_name,
                email=payload.email,
            )
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="邮箱已被占用",
        )

    return to_user_response(current)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    require_csrf(request)
    async with session.begin():
        repository = ProfileRepository(session)
        current = await repository.get_by_id(user.id)
        if current is None or not verify_password(
            payload.current_password, current.password_hash
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前密码不正确",
            )
        current.password_hash = hash_password(payload.new_password)

    set_session_cookie(response, create_access_token(user.id, current.token_version or 0))
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
