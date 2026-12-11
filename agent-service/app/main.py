import asyncio
import fcntl
import os
import socket
import sys
from pathlib import Path

# 支持直接运行脚本（python app/main.py）：把项目根目录加入 sys.path，保证 app 包可导入
# 必须放在所有 app.* 导入之前，否则脚本模式下会因 app 包不在 sys.path 而报 ModuleNotFoundError
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contextlib import asynccontextmanager, suppress
from app.infra.checkpointer import (
    close_checkpointer,
    init_checkpointer,
)

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings

# HF 镜像不可达时用本地缓存离线加载，避免启动阶段反复重试 SSL
if settings.rag.hf_offline:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

from app.core.logging import configure_logging, get_logger
from app.modules.auth.router import router as auth_router
from app.modules.document.router import router as document_router
from app.modules.chat_thread.router import router as chat_thread_router
from app.modules.chat.router import router as chat_router
from app.modules.profile.router import router as profile_router
import uvicorn
from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from app.core.exceptions import (
    ApplicationError,
    application_error_handler,
    error_envelope,
    http_exception_handler,
    validation_error_handler,
)
from app.core.observability import shutdown_langfuse
from app.core.ratelimit import PLAN_LIMITS, plan_for_role, rate_limiter
from app.core.request_context import RequestContextMiddleware
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.models import User
from fastapi.responses import JSONResponse
from fastapi import  Request
from app.agents.orchestrator import init_orchestrator

# 初始化日志系统：按 .env 里的 LOGGING_LEVEL 决定日志级别
configure_logging(settings.logging.level)
logger = get_logger(__name__)

# 生命周期管理：应用启动时先检查数据库连通性，关闭时释放连接池
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"【{settings.app.name}】应用启动中...")
    from app.core.prompt_management import initialize_prompts
    from app.infra.database import check_database, close_database
    from app.infra.email import get_email_service
    from app.rag.runtime import close_rag, warmup_rag
    warmup_task: asyncio.Task | None = None
    try:
        # 1.检查业务数据库连接
        await check_database()
        # 2.初始化checkpointer
        checkpointer = await init_checkpointer()
        # 3.校验邮件提供方配置（生产缺少配置时启动即失败）
        get_email_service()
        # 4.加载 Prompt 快照（Langfuse production，失败回退代码默认值）
        await initialize_prompts()
        # 5.初始化网管助手Agent
        app.state.agent = await init_orchestrator(checkpointer)
        # 6.可选后台预热：默认关闭，开启时不阻塞启动
        if settings.rag.warmup_on_startup:
            warmup_task = asyncio.create_task(warmup_rag())
            app.state.rag_warmup = warmup_task
        yield
    finally:
        logger.info("应用关闭中... ")
        if warmup_task is not None and not warmup_task.done():
            warmup_task.cancel()
            with suppress(asyncio.CancelledError):
                await warmup_task
        # 3.关闭checkpointer连接池
        await close_checkpointer()
        # 4.关闭SQLAlchemy连接池
        await close_database()
        # 5.关闭RAG资源
        close_rag()
        # 6.刷新并关闭 Langfuse，确保退出前的 trace 全部上报
        shutdown_langfuse()


async def enforce_chat_rate_limit(
    user: User = Depends(get_current_user),
) -> None:
    plan = plan_for_role(user.role)
    allowed, retry_after = rate_limiter.allow(
        f"user:{user.id}",
        PLAN_LIMITS[plan],
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="请求过于频繁，请稍后再试",
            headers={"Retry-After": str(retry_after)},
        )


# 创建 FastAPI 应用：title 显示在 /docs 页面，debug 控制是否输出详细错误
app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan,  # 把上面的生命周期函数挂到应用上
)

# 每个请求绑定 request_id，并兜底未处理异常（500 不返回堆栈）
app.add_middleware(RequestContextMiddleware)

# 注册统一错误信封处理器
app.add_exception_handler(ApplicationError, application_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)

# 注册各业务模块路由
app.include_router(auth_router)
app.include_router(document_router)
app.include_router(chat_thread_router)
app.include_router(
    chat_router,
    dependencies=[Depends(enforce_chat_rate_limit)],
)
app.include_router(profile_router)

@app.get("/health", summary="健康检测接口")
async def health_check() -> dict[str, str]:
    # 最小可用接口：部署后用浏览器/探针访问 /health 就能确认服务活着
    logger.info("执行健康检查")
    return {"status": "ok"}


def _check_milvus() -> bool:
    from pymilvus import MilvusClient

    client = MilvusClient(uri=settings.rag.milvus_url, timeout=5)
    try:
        return bool(client.has_collection(settings.rag.collection))
    finally:
        client.close()


@app.get("/ready", summary="就绪检查接口")
async def ready_check() -> JSONResponse:
    from app.infra.database import check_database

    postgres_ok = False
    milvus_ok = False
    try:
        await asyncio.wait_for(check_database(), timeout=5)
        postgres_ok = True
    except Exception:
        logger.warning("就绪检查 Postgres 失败", exc_info=True)
    try:
        milvus_ok = await asyncio.to_thread(_check_milvus)
    except Exception:
        logger.warning("就绪检查 Milvus 失败", exc_info=True)

    ready = postgres_ok and milvus_ok
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "postgres": postgres_ok,
            "milvus": milvus_ok,
        },
    )

# 统一处理异常信息，发现是ChatThreadNotFoundError，返回对应的错误状态码和错误信息
@app.exception_handler(ChatThreadNotFoundError)
def handle_chat_thread_not_found(
    request: Request,
    exc: ChatThreadNotFoundError,
) -> JSONResponse:
    # 先记一条错误日志，方便排查是哪个请求触发的
    logger.error(f"处理异常, 请求路径: {request.url}, 异常信息: {exc}")
    return JSONResponse(
        status_code=404,
        content=error_envelope(
            "CHAT_THREAD_NOT_FOUND",
            "会话不存在或者不属于当前用户",
        ),
    )

def _port_in_use(host: str, port: int) -> bool:
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((probe_host, port)) == 0


def _acquire_instance_lock():
    """进程级锁，避免两个实例在端口绑定前同时通过预检。"""
    lock_path = Path(__file__).resolve().parents[1] / "logs" / "backend.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        logger.error("已有另一个后端实例在运行（backend.lock 被占用），请先停止它再启动。")
        raise SystemExit(1)
    return handle


if __name__ == "__main__":
    # 直接 python -m app.main 启动时走这里；uvicorn 负责真正跑 HTTP 服务
    _lock = _acquire_instance_lock()
    if _port_in_use(settings.app.host, settings.app.port):
        logger.error(
            f"端口 {settings.app.port} 已被占用，可能已有后端在运行；请先停止另一个实例再启动。"
        )
        raise SystemExit(1)
    uvicorn.run(
        "app.main:app",
        host=settings.app.host,
        port=settings.app.port,
        reload=False
    )
