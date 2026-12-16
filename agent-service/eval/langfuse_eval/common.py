from __future__ import annotations

from typing import Any


class FailureRecorder:
    """记录未能产出 Evaluation 的指标原因（返回 None 的路径）。"""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], str] = {}

    def record(self, item_id: str, metric_name: str, reason: str) -> None:
        self._records[(str(item_id), metric_name)] = reason

    def get(self, item_id: str, metric_name: str) -> str | None:
        return self._records.get((str(item_id), metric_name))

    def snapshot(self) -> dict[tuple[str, str], str]:
        return dict(self._records)


def output_item_id(output: Any, input_data: Any = None) -> str:
    if isinstance(output, dict) and output.get("id"):
        return str(output["id"])
    if isinstance(input_data, dict) and input_data.get("id"):
        return str(input_data["id"])
    return ""


def output_question(output: Any, input_data: Any = None) -> str:
    if isinstance(output, dict) and output.get("question"):
        return str(output["question"])
    if isinstance(input_data, dict) and input_data.get("question"):
        return str(input_data["question"])
    if isinstance(input_data, str):
        return input_data
    return ""
