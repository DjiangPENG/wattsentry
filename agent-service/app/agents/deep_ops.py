"""基于 DeepAgents 的运维方案子代理。"""

from __future__ import annotations

from typing import Annotated

from deepagents import DeepAgentState, create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.middleware.filesystem import FilesystemPermission
from deepagents.middleware.subagents import SubAgent
from langchain.agents.middleware import TodoListMiddleware
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.agents.prompts import (
    CATALOG_PROMPT,
    KNOWLEDGE_PROMPT,
    SYSTEM_PROMPT,
    WEB_PROMPT,
    WRITER_PROMPT,
)
from app.agents.schemas import (
    AdditionalInfo,
    AgentContext,
    TraceStep,
    merge_additional_info,
    merge_trace_info,
)
from app.agents.tools import (
    query_candidate_documents,
    retrieve_document_chunks,
    save_ops_plan,
    search_5g_web,
)
from app.core.config import APP_ROOT, settings

SENSITIVE_PATHS = [
    "/.env",
    "/agent-service/.env",
    "/.git/**",
    "/deploy/milvus/user.yaml",
]


class DeepOpsState(DeepAgentState):
    """保留现有来源与思考过程字段，供 chat/service.py 写回。"""

    additional_info: Annotated[
        dict[str, AdditionalInfo],
        merge_additional_info,
    ]
    trace_info: Annotated[
        dict[str, list[TraceStep]],
        merge_trace_info,
    ]


def build_subagents() -> list[SubAgent]:
    return [
        {
            "name": "knowledge",
            "description": (
                "库内文档检索子代理。用于查询操作步骤、参数、阈值和文档条目；"
                "只返回带 ref 引用的证据。"
            ),
            "system_prompt": KNOWLEDGE_PROMPT,
            "tools": [retrieve_document_chunks],
        },
        {
            "name": "catalog",
            "description": (
                "候选文档子代理。用于按文档类型查询设备手册、故障处理、"
                "运维规程和常见问题资料。"
            ),
            "system_prompt": CATALOG_PROMPT,
            "tools": [query_candidate_documents],
        },
        {
            "name": "web",
            "description": (
                "联网检索子代理。用于补充实时网页信息；结果带 URL 与 web 引用。"
            ),
            "system_prompt": WEB_PROMPT,
            "tools": [search_5g_web],
        },
        {
            "name": "writer",
            "description": (
                "方案写作子代理。基于上游库内与网页证据成稿，"
                "严格区分 ref 与 web 引用。"
            ),
            "system_prompt": WRITER_PROMPT,
            "tools": [],
        },
    ]


def _build_model():
    return init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        timeout=60,
        max_retries=2,
        extra_body={"thinking": {"type": "disabled"}},
    )


async def init_advisor(checkpointer: AsyncPostgresSaver | None = None):
    """初始化 DeepAgents 运维方案子代理。"""
    model = _build_model()
    backend = FilesystemBackend(
        root_dir=APP_ROOT.parent,
        virtual_mode=True,
    )
    return create_deep_agent(
        model=model,
        tools=[
            query_candidate_documents,
            retrieve_document_chunks,
            save_ops_plan,
        ],
        system_prompt=SYSTEM_PROMPT,
        subagents=build_subagents(),
        middleware=[TodoListMiddleware()],
        memory=["/AGENTS.md"],
        backend=backend,
        permissions=[
            FilesystemPermission(
                operations=["read", "write"],
                paths=SENSITIVE_PATHS,
                mode="deny",
            ),
        ],
        checkpointer=checkpointer,
        context_schema=AgentContext,
        state_schema=DeepOpsState,
    )


__all__ = [
    "DeepOpsState",
    "build_subagents",
    "init_advisor",
]
