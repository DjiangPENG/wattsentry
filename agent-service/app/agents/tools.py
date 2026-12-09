import asyncio
import json
from uuid import uuid4

import httpx
from langchain.tools import ToolRuntime,tool
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.config import get_stream_writer
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError

from app.core.config import settings
from app.core.logging import get_logger
from app.infra.database import AsyncSessionFactory
from app.modules.document.models import KnowledgeDoc
from app.modules.document.service import DocumentService
from app.agents.schemas import AgentContext
from app.modules.ops_plan.schemas import OpsPlanCreate
from app.modules.ops_plan.service import OpsPlanService
from langgraph.types import interrupt

logger = get_logger(__name__)

# 工具出错时返回给模型的文案：工具必须始终返回结果，
# 否则图会在「AI 声明了 tool_calls」之后中断，留下非法的会话历史
DB_ERROR_MESSAGE = "工具执行失败，请告知用户稍后重试。"
RAG_TIMEOUT_MESSAGE = "文档检索超时，请告知用户稍后重试。"
RAG_ERROR_MESSAGE = "文档检索服务暂时不可用，请告知用户稍后重试。"
WEB_SEARCH_ERROR_MESSAGE = "联网检索暂时不可用，请稍后重试。"

# 证据量低于任一阈值时给模型 low_evidence 标记，由提示词决定谨慎回答或拒答
MIN_EVIDENCE_SOURCES = 2
MIN_EVIDENCE_CHARS = 200

SAVE_REQUEST_MARKERS = ("保存", "存为", "存起来", "存一下", "存入", "写入", "落库", "入库")
SAVE_CONFIRMATIONS = {
    "可以",
    "好",
    "好的",
    "行",
    "确认",
    "同意",
    "是的",
    "是",
    "没问题",
    "保存",
    "对",
}


def _explicit_save_request(runtime: ToolRuntime[AgentContext]) -> bool:
    """用户明确要求保存，或刚回答完「是否保存」的追问时才允许中断。"""
    state = getattr(runtime, "state", None)
    if state is None:
        return True
    messages = (
        state.get("messages", [])
        if isinstance(state, dict)
        else getattr(state, "messages", [])
    )
    if not messages:
        return True

    human_index = next(
        (
            index
            for index in range(len(messages) - 1, -1, -1)
            if isinstance(messages[index], HumanMessage)
        ),
        None,
    )
    if human_index is None:
        return True

    text = (messages[human_index].text or "").strip()
    if any(marker in text for marker in SAVE_REQUEST_MARKERS):
        return True
    if text.rstrip("。！!，,") not in SAVE_CONFIRMATIONS:
        return False

    for message in reversed(messages[:human_index]):
        if isinstance(message, AIMessage) and message.text:
            return "保存" in message.text
    return False


def _has_low_evidence(sources: dict) -> bool:
    if len(sources) < MIN_EVIDENCE_SOURCES:
        return True
    total_chars = sum(
        len(entry.get("content") or "")
        for entry in sources.values()
        if isinstance(entry, dict)
    )
    return total_chars < MIN_EVIDENCE_CHARS

@tool
async def query_candidate_documents(
    doc_types: list[str],
    version_min: str | None = None,
    limit_per_type: int = 5,
):
    """按文档类型查询候选储能运维资料。用户需要资料推荐、处置组合或方案生成时使用。

    Args:
        doc_types: 文档类型列表。manual=设备手册，fault_guide=故障处理，
            inspection=运维规程与标准，faq=常见问题与典型案例。
        version_min: 只返回版本不低于该值的文档。
        limit_per_type: 每类最多返回的文档数量，默认 5。
    """

    try:
        # 工具自己开一个数据库会话：工具调用与 Web 请求不在同一个请求上下文里
        async with AsyncSessionFactory() as session:
            service = DocumentService(session)
            documents: list[KnowledgeDoc] = await service.list_candidates(
                doc_types,
                version_min,
                limit_per_type,
            )
            # jsonable_encoder 把 ORM 对象转成纯 dict/list，方便交给模型
            return jsonable_encoder(documents)
    except Exception:
        logger.exception("查询候选文档失败")
        return {"error": DB_ERROR_MESSAGE}

@tool
async def save_ops_plan(
    plan: OpsPlanCreate,
    runtime: ToolRuntime[AgentContext],
) -> dict[str, str]:
    """在用户明确要求保存后，保存当前储能运维方案。

    只有用户明确要求保存时才调用；不要用本工具展示或代替方案正文。
    每个方案项必须引用候选查询返回的真实 doc_id，至少选择一份文档。

    字段语义：
        scenario: 故障现象或工况，例如“PCS 报 E-021 过温降额”。
        user_profile: 设备画像，例如电站规模、电池与 PCS 型号、投运年限、环境温度。
        items[].action: 建议动作。
        items[].expected_effect: 预期效果或验收标准。
    """

    if not _explicit_save_request(runtime):
        return {
            "message": "用户尚未明确要求保存。请先完整输出方案正文，并在结尾询问是否需要保存；不要主动保存。"
        }

    decision = interrupt(  # 中断执行，把方案发给用户看看
        {
            "kind": "plan",
            "plan": plan.model_dump(mode="json"),  # 要展示给用户的方案内容
            "confirm_info": "是否确认保存这份运维推荐方案？",
            "action": ["approve", "edit", "reject"],  # 前端可回传的三种选择
            "allow_edit": True,
        }
    )
    # interrupt 会暂停 Graph；用户在前端确认后，Graph 带着 decision 从这里继续执行
    if not isinstance(decision, dict):
        return {"message": "已取消：恢复值格式错误"}

    action = decision.get("action")
    if action == "edit":
        try:
            plan = OpsPlanCreate.model_validate(decision.get("plan"))
        except ValidationError:
            return {"message": "已取消：编辑后的方案格式错误"}
    elif action != "approve":
        reason = decision.get("reject_reason")
        return {"message": f"用户取消保存运维方案, 原因:{reason or '未填写'}"}

    interrupt_id = decision.get("_interrupt_id")
    thread_id = str((runtime.config.get("configurable") or {}).get("thread_id") or "")
    idempotency_key = (
        f"{thread_id}:{interrupt_id}" if thread_id and interrupt_id else None
    )

    async with AsyncSessionFactory() as session:
        if action == "edit":
            document_service = DocumentService(session)
            missing_doc_ids = [
                item.doc_id
                for item in plan.items
                if await document_service.get_document(item.doc_id) is None
            ]
            if missing_doc_ids:
                missing = "、".join(str(doc_id) for doc_id in missing_doc_ids)
                return {"message": f"已取消：引用的文档不存在（{missing}）"}

        service = OpsPlanService(session)
        plan_id = await service.create_plan(
            user_id=runtime.context.user_id,
            data=plan,
            idempotency_key=idempotency_key,
        )

    return {
        "plan_id": str(plan_id),
        "message": "运维方案保存成功",
    }

@tool
async def retrieve_document_chunks(
    query: str,
    doc_id: int = 0,
    k: int = 5,
) -> str:
    """跨储能运维知识库检索文档条目，默认检索全部文档。

    用户没有点名具体文档时不要传 doc_id，也不要在调用前追问文档 ID；
    不要根据检索结果自行猜测或缩小到某份文档。只有用户明确点名某份文档
    （给出文档名称或 ID）时，才传入该文档的 ID。

    Args:
        query: 需要从文档中查询的问题，尽量带上设备型号、告警码或工况。
        doc_id: 可选。用户点名的运维文档 ID；省略或为 0 时跨全部文档检索。
        k: 返回的父块数量，默认 5。
    """
    from app.rag.runtime import get_rag  # 延迟导入，避免应用启动时加载向量模型

    # 每次检索生成独立前缀，避免同一轮多次检索的局部编号互相覆盖
    ref_prefix = f"ref-{uuid4().hex[:6]}"
    try:
        # 首次加载模型可能耗时；放到工作线程，避免阻塞事件循环
        runtime = await asyncio.to_thread(get_rag)
        # 检索依赖 Ollama/Milvus，外部服务不可用时会一直挂着，必须设超时
        result = await asyncio.wait_for(
            runtime.retriever.retrieve_assembled(
                query,
                k,
                doc_id,
                ref_prefix=ref_prefix,
            ),
            timeout=settings.rag.retrieve_timeout,
        )
    except TimeoutError:
        logger.warning(
            f"文档检索超时: doc_id={doc_id}, timeout={settings.rag.retrieve_timeout}s"
        )
        return RAG_TIMEOUT_MESSAGE
    except Exception:
        logger.exception(f"文档检索失败: doc_id={doc_id}")
        return RAG_ERROR_MESSAGE

    if not result.sources:
        return json.dumps({"empty": True}, ensure_ascii=False)

    # 来源不经过模型，直接作为自定义事件推给前端（未开启流式时 writer 是空实现）
    writer = get_stream_writer()
    writer({"type": "additional_info", "data": result.sources})

    # 以JSON格式返回，模型按 ref-xxx 标注引用
    if not _has_low_evidence(result.sources):
        return result.text

    payload = json.loads(result.text)
    payload["low_evidence"] = True
    return json.dumps(payload, ensure_ascii=False)


@tool
async def search_5g_web(query: str, top_k: int = 5) -> str:
    """检索最新网页资料，用于补充库内文档没有的实时信息。

    返回结果带有 `web-xxxx-001` 引用与 URL；引用网页事实时必须逐字使用这些 ref。
    只用于联网检索子代理。

    Args:
        query: 需要联网检索的问题或关键词。
        top_k: 返回的网页数量，默认 5。
    """
    top_k = max(1, min(top_k, 10))
    ref_prefix = f"web-{uuid4().hex[:6]}"
    try:
        async with httpx.AsyncClient(
            base_url=settings.llm.base_url,
            timeout=settings.rag.retrieve_timeout,
        ) as client:
            response = await client.post(
                "/v1/tools/search",
                headers={"Authorization": f"Bearer {settings.llm.api_key}"},
                json={"query": query, "max_results": top_k},
            )
            response.raise_for_status()
            payload = response.json()
    except Exception:
        logger.exception(f"联网检索失败: query={query}")
        return json.dumps(
            {"error": WEB_SEARCH_ERROR_MESSAGE},
            ensure_ascii=False,
        )

    raw_items = (
        payload.get("results")
        or payload.get("data")
        or payload.get("items")
        or payload.get("web_pages")
        or []
    )
    if isinstance(raw_items, dict):
        raw_items = (
            raw_items.get("results")
            or raw_items.get("items")
            or []
        )

    results: list[dict[str, str]] = []
    for index, item in enumerate(raw_items[:top_k], start=1):
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or item.get("link") or "")
        title = str(item.get("title") or item.get("name") or "")
        content = str(
            item.get("content")
            or item.get("snippet")
            or item.get("text")
            or item.get("summary")
            or ""
        )
        if not url and not content:
            continue
        results.append(
            {
                "ref": f"{ref_prefix}-{index:03d}",
                "title": title,
                "url": url,
                "content": content,
            }
        )

    if not results:
        return json.dumps(
            {"query": query, "results": [], "empty": True},
            ensure_ascii=False,
        )
    return json.dumps(
        {"query": query, "results": results},
        ensure_ascii=False,
    )
