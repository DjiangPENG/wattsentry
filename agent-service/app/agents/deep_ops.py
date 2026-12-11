"""基于 DeepAgents 的运维方案子代理。"""

from __future__ import annotations

from typing import Annotated

from deepagents import DeepAgentState, create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.middleware.filesystem import FilesystemPermission
from deepagents.middleware.subagents import SubAgent
from deepagents.middleware.summarization import (
    SummarizationMiddleware,
    SummarizationToolMiddleware,
)
from langchain.agents.middleware import TodoListMiddleware
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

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
from app.core.prompt_management import (
    ADVISOR_SYSTEM_PROMPT,
    CONTEXT_SUMMARY_PROMPT,
    SUBAGENT_CATALOG_PROMPT,
    SUBAGENT_KNOWLEDGE_PROMPT,
    SUBAGENT_WEB_PROMPT,
    SUBAGENT_WRITER_PROMPT,
    get_prompt_text,
    prompt_model_metadata,
)

SENSITIVE_PATHS = [
    "/.env",
    "/agent-service/.env",
    "/.git/**",
    "/deploy/milvus/user.yaml",
]

SUMMARY_TRIGGER = ("fraction", 0.85)
SUMMARY_KEEP = ("fraction", 0.10)
SUMMARY_TRIM_TOKENS = None

SUBAGENT_PROMPTS = {
    "knowledge": SUBAGENT_KNOWLEDGE_PROMPT,
    "catalog": SUBAGENT_CATALOG_PROMPT,
    "web": SUBAGENT_WEB_PROMPT,
    "writer": SUBAGENT_WRITER_PROMPT,
}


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
            "system_prompt": get_prompt_text(SUBAGENT_KNOWLEDGE_PROMPT),
            "tools": [retrieve_document_chunks],
        },
        {
            "name": "catalog",
            "description": (
                "候选文档子代理。用于按文档类型查询设备手册、故障处理、"
                "运维规程和常见问题资料。"
            ),
            "system_prompt": get_prompt_text(SUBAGENT_CATALOG_PROMPT),
            "tools": [query_candidate_documents],
        },
        {
            "name": "web",
            "description": (
                "联网检索子代理。用于补充实时网页信息；结果带 URL 与 web 引用。"
            ),
            "system_prompt": get_prompt_text(SUBAGENT_WEB_PROMPT),
            "tools": [search_5g_web],
        },
        {
            "name": "writer",
            "description": (
                "方案写作子代理。基于上游库内与网页证据成稿，"
                "严格区分 ref 与 web 引用。"
            ),
            "system_prompt": get_prompt_text(SUBAGENT_WRITER_PROMPT),
            "tools": [],
        },
    ]


def _build_model(prompt_name: str = ADVISOR_SYSTEM_PROMPT):
    return init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        timeout=300,
        max_retries=2,
        extra_body={"thinking": {"type": "disabled"}},
        # fractional 摘要阈值需要模型上下文上限；DeepSeek 客户端不内置该 profile
        profile={"max_input_tokens": 128000},
        metadata=prompt_model_metadata(prompt_name),
    )


async def init_advisor(checkpointer: AsyncPostgresSaver | None = None):
    """初始化 DeepAgents 运维方案子代理。"""
    model = _build_model(ADVISOR_SYSTEM_PROMPT)
    summary_model = _build_model(CONTEXT_SUMMARY_PROMPT)
    backend = FilesystemBackend(
        root_dir=APP_ROOT.parent,
        virtual_mode=True,
    )
    summarization = SummarizationMiddleware(
        summary_model,
        backend=backend,
        trigger=SUMMARY_TRIGGER,
        keep=SUMMARY_KEEP,
        trim_tokens_to_summarize=SUMMARY_TRIM_TOKENS,
        summary_prompt=get_prompt_text(CONTEXT_SUMMARY_PROMPT),
    )
    compact_tool = SummarizationToolMiddleware(summarization)
    subagents = build_subagents()
    for subagent in subagents:
        subagent["model"] = _build_model(SUBAGENT_PROMPTS[subagent["name"]])
    return create_deep_agent(
        model=model,
        tools=[
            query_candidate_documents,
            retrieve_document_chunks,
            save_ops_plan,
        ],
        system_prompt=get_prompt_text(ADVISOR_SYSTEM_PROMPT),
        subagents=subagents,
        middleware=[TodoListMiddleware(), summarization, compact_tool],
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
    "SUMMARY_KEEP",
    "SUMMARY_TRIGGER",
    "SUMMARY_TRIM_TOKENS",
    "build_subagents",
    "init_advisor",
]
