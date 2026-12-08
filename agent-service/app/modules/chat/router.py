from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.auth.csrf import require_csrf
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.models import User

from .exceptions import ChatBusyError
from .schemas import ChatRequest, SuggestionRequest, SuggestionResponse
from .service import ChatPreflight, ChatService
from .thread_lock import thread_locks

router = APIRouter(
    prefix="/api/v1/chat",
    tags=["与AI对话接口"],
    dependencies=[Depends(require_csrf)],
)


def get_chat_service(
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    # 1.创建ChatService
    agent = request.app.state.agent
    return ChatService(session, agent)


async def get_chat_context(
    payload: ChatRequest,
    user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> AsyncIterator[tuple[ChatRequest, int, ChatService, ChatPreflight]]:
    # 依赖在流式响应开始前执行，因此这里抛出的业务异常仍能返回 404/409/422
    preflight = await service.preflight(user.id, payload)

    if not thread_locks.try_enter(payload.thread_id):
        raise ChatBusyError

    try:
        # yield 依赖在 SSE 流结束后清理，finally 覆盖正常结束、异常和客户端断开
        yield payload, user.id, service, preflight
    finally:
        thread_locks.exit(payload.thread_id)


@router.post("", response_class=EventSourceResponse)
async def chat(
    context: tuple[ChatRequest, int, ChatService, ChatPreflight] = Depends(
        get_chat_context
    ),
):
    # 真正的模型调用/工具调用都在 service.stream_chat 里，这里只负责把事件转发给前端
    request, user_id, service, preflight = context
    async for sse in service.stream_chat(user_id, request, preflight):
        yield sse


@router.post("/suggestion", response_model=SuggestionResponse)
async def suggest(
    payload: SuggestionRequest,
    user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
):
    suggestion = await service.suggest(user.id, payload.thread_id)
    return SuggestionResponse(suggestion=suggestion)
