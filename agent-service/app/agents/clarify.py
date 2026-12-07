"""方案生成前的储能场景澄清节点。"""

from __future__ import annotations

from langgraph.types import interrupt

# 一次澄清把场景与目标两类问题合并到同一个中断里
QUESTIONS = [
    {
        "id": "scene",
        "text": "现场更接近哪种情况？",
        "options": [
            "设备过温/降额",
            "电池簇压差",
            "并网功率因数",
            "告警/故障排查",
        ],
        "allow_text": True,
    },
    {
        "id": "goal",
        "text": "最想先拿到什么？",
        "options": [
            "原因定位",
            "处置步骤",
            "恢复/验收条件",
        ],
        "allow_text": True,
    },
]

# 消息里出现这些词，说明已经有足够的储能场景信息，不必再问
SCENE_KEYWORDS = (
    "过温",
    "降额",
    "压差",
    "功率因数",
    "热失控",
    "告警",
    "故障",
    "液冷",
    "并网",
    "消防",
    "PCS",
    "BMS",
    "EMS",
    "电池簇",
)

# 用户明确要方案时，才考虑澄清；文档条目问答不经过 clarify
PLAN_REQUEST_MARKERS = (
    "方案",
    "处置组合",
    "推荐一份",
    "制定一份",
    "出一份",
    "生成一份",
    "做个计划",
)

DOC_QUESTION_MARKERS = (
    "文档",
    "手册",
    "条目",
    "步骤",
    "参数",
    "阈值",
    "判定",
    "标准",
    "是什么",
    "多少",
)


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def needs_clarification(message: str, state: dict) -> bool:
    """方案请求缺少场景信息且尚未澄清时返回 True。"""
    if state.get("clarify_answers"):
        return False

    text = message or ""
    if _contains_any(text, SCENE_KEYWORDS):
        return False
    if _contains_any(text, PLAN_REQUEST_MARKERS):
        return True
    if _contains_any(text, DOC_QUESTION_MARKERS):
        return False
    return False


def clarify_node(_state: dict) -> dict:
    """暂停并一次问清场景与目标；恢复值按问题 id 写入状态。"""
    answers = interrupt({"kind": "clarify", "questions": QUESTIONS})
    if not isinstance(answers, dict):
        answers = {}
    return {
        "clarify_answers": {
            str(key): str(value)
            for key, value in answers.items()
        }
    }


__all__ = [
    "DOC_QUESTION_MARKERS",
    "PLAN_REQUEST_MARKERS",
    "QUESTIONS",
    "SCENE_KEYWORDS",
    "clarify_node",
    "needs_clarification",
]
