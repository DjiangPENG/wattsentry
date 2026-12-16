from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
EVAL_DIR = PACKAGE_DIR.parent
PROJECT_ROOT = EVAL_DIR.parent

DEFAULT_DATASET = "wattsentry-retrieval-v1"
DEFAULT_SEED = PROJECT_ROOT / "datasets" / "wattsentry_retrieval_v1.json"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "reports" / "langfuse_eval"
DEFAULT_COLLECTED_FILE = DEFAULT_OUTPUT_DIR / "collected.jsonl"
DEFAULT_BAD_CASE_THRESHOLD = 0.7

ALL_MODES = ("collect", "ragas", "deepeval", "all")
EVAL_MODES = ("ragas", "deepeval", "all")

RAGAS_METRIC_KEYS = (
    "faithfulness",
    "context_precision",
    "context_recall",
    "answer_relevancy",
)
DEEPEVAL_METRIC_KEYS = ("answer_relevancy", "faithfulness")

RAGAS_EVALUATION_NAMES = {key: f"ragas.{key}" for key in RAGAS_METRIC_KEYS}
DEEPEVAL_EVALUATION_NAMES = {
    key: f"deepeval.{key}" for key in DEEPEVAL_METRIC_KEYS
}

RAGAS_CSV_COLUMNS = (
    "id",
    "question",
    "answer",
    "contexts",
    "faithfulness",
    "context_precision",
    "context_recall",
    "answer_relevancy",
    "trace_id",
)
RAGAS_CSV_METRIC_COLUMNS = {
    "faithfulness": "ragas.faithfulness",
    "context_precision": "ragas.context_precision",
    "context_recall": "ragas.context_recall",
    "answer_relevancy": "ragas.answer_relevancy",
}

BAD_CASE_COLUMNS = (
    "id",
    "question",
    "answer",
    "ragas_faithfulness",
    "ragas_context_precision",
    "ragas_context_recall",
    "ragas_answer_relevancy",
    "deepeval_faithfulness",
    "deepeval_answer_relevancy",
    "low_metrics",
    "reason",
    "context_summary",
    "attribution",
)
BAD_CASE_METRIC_COLUMNS = {
    "ragas_faithfulness": "ragas.faithfulness",
    "ragas_context_precision": "ragas.context_precision",
    "ragas_context_recall": "ragas.context_recall",
    "ragas_answer_relevancy": "ragas.answer_relevancy",
    "deepeval_faithfulness": "deepeval.faithfulness",
    "deepeval_answer_relevancy": "deepeval.answer_relevancy",
}

ATTRIBUTION_CANDIDATES = (
    "检索漏召回或排序问题",
    "提示词或回答风格问题",
    "上下文噪声或逻辑问题",
    "采集或评测异常",
    "待人工复核",
)

ARTIFACT_FILES = {
    "ragas_csv": "ragas_qa.csv",
    "deepeval_json": "deepeval_qa.json",
    "bad_cases_csv": "bad_cases.csv",
    "report_md": "report_qa.md",
}
