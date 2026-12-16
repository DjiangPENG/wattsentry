from __future__ import annotations

from typing import Any


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def extract_input(item: Any) -> Any:
    return _get(item, "input")


def extract_question(item: Any) -> str:
    input_data = extract_input(item)
    if isinstance(input_data, str):
        return input_data.strip()
    if isinstance(input_data, dict):
        question = input_data.get("question")
        return str(question).strip() if question is not None else ""
    question = _get(input_data, "question") if input_data is not None else None
    return str(question).strip() if question is not None else ""


def extract_dataset_item_id(item: Any) -> str:
    item_id = _get(item, "id")
    if item_id:
        return str(item_id)
    metadata = _get(item, "metadata")
    if isinstance(metadata, dict) and metadata.get("id"):
        return str(metadata["id"])
    input_data = extract_input(item)
    if isinstance(input_data, dict) and input_data.get("id"):
        return str(input_data["id"])
    return ""


def extract_item_type(item: Any) -> str | None:
    metadata = _get(item, "metadata")
    if isinstance(metadata, dict) and metadata.get("type"):
        return str(metadata["type"])
    input_data = extract_input(item)
    if isinstance(input_data, dict) and input_data.get("type"):
        return str(input_data["type"])
    return None
