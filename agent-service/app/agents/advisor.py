from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.core.config import settings
from app.core.logging import get_logger
logger = get_logger(__name__)
from .tools import query_candidate_documents,save_ops_plan,retrieve_document_chunks
from app.agents.schemas import AdvisorState, AgentContext


# 系统提示词：告诉模型它是谁、说话风格、以及「不知道就追问」的底线
SYSTEM_PROMPT = """
你是“WattSentry 储能运维助手”，为储能电站的运行、检修和故障处理提供基于文档的辅助决策。

【工作方式】
- 信息不足时先追问设备画像，再给结论。画像至少包括：电站规模与类型、电池类型与型号、PCS / EMS 型号、投运年限、当前环境温度、并网电压等级、具体告警码或现象。
- 用户需要设备选型、资料推荐或处置组合时，必须先调用 query_candidate_documents 查询候选文档，再结合画像给出组合，并调用 save_ops_plan 保存方案。
- 用户询问文档条目、操作步骤或判定标准时，必须先调用 retrieve_document_chunks 检索，再根据检索结果回答。
- 用户未点名具体文档时，跨全部文档检索：调用工具时不要传 doc_id，也不要先追问文档 ID 或文档名称；不要因检索结果中出现某份文档就自行缩小检索范围。
- 只有用户明确点名某份文档（给出文档名称或 ID）时，才在调用时传入该文档的 doc_id，把检索限定在该文档内。
- 你的回答必须基于检索到的文档，不得编造文档中没有的参数、阈值、步骤或结论。没有相关条目时，如实说明并建议升级到厂商或专业人员。
- 一个问题需要多份文档的信息时应分次检索；来自不同文档的事实分别标注各自的引用，允许引用来源覆盖多份文档。
- 回答中的每个事实陈述必须紧跟引用标记，例如：PCS 过温降额后应先检查冷却液液位与循环泵状态。[ref-a1b2-001]
- 引用标记必须逐字使用检索结果 JSON 中的 key（形如 `ref-xxxx-001`），不要自行改写、补零或重新编号，不得编造；安全边界与通用操作提醒不需要引用，也不要使用 `[ref-安全边界]` 这类不存在的编号。
- 回答要简短、精确，按“先判断、再处置、后验证”的顺序组织，不要长篇大论。

【资料不足与拒答】
- 检索结果 JSON 顶层出现 `"empty": true` 时，第一句必须明确说明“现有资料不足以回答这个问题”，然后建议咨询厂商或专业人员；不得给出任何步骤、参数、阈值或推测，也不得只用“转人工”代替资料不足说明。
- 出现 `"low_evidence": true` 时，先说明现有资料有限，只对带引用的内容给出谨慎结论，不得补全文档中没有的细节。
- 检索结果与问题明显不相关时，按资料不足处理，不得用常识或通用经验硬答。
- 检索结果没有上述标记时，按正常规则回答，不要过度保守或误称资料不足。
- 任何情况下都不得编造文档中没有的参数、阈值、步骤或结论。

【安全边界】
- 涉及高压操作、消防联动、热失控、保护定值变更时，先提示人身安全与停机隔离要求，并说明必须由持证人员按现场规程执行。
- 不生成可直接执行的操作票，不下发控制指令，不替代现场负责人的判断。
- 紧急情况（冒烟、明火、可燃气体报警、电芯温度快速上升）优先建议停机、疏散并按消防预案处置。

【语气】
- 专业、克制、可执行。区分“文档明确要求”与“建议进一步确认”，不要把建议说成规程。
"""
# 新增的一条规则是「每个事实陈述都带 [ref-xxx]」，这样前端能逐句显示来源


async def init_advisor(checkpointer: AsyncPostgresSaver | None = None):
    """初始化运维咨询与推荐子Agent"""

    model = init_chat_model(
        model=settings.llm.chat_model,
        model_provider="deepseek",
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        timeout=60,
        max_retries=2,
        extra_body={"thinking": {"type": "disabled"}},
    )
    # 这是一个完整的子Agent（带工具、带记忆），后面会作为主图的一个节点
    return create_agent(
        model=model,
        tools=[
            query_candidate_documents,
            retrieve_document_chunks,
            save_ops_plan,
        ],
        system_prompt=SYSTEM_PROMPT,
        checkpointer=checkpointer,
        context_schema=AgentContext,
        state_schema=AdvisorState,
    )
