"""端到端采集共用的 HTTP 登录、会话创建与 SSE 解析函数。

只依赖 httpx，供 `eval/run_baseline.py` 与回答质量评测的采集命令复用。
"""

from __future__ import annotations

import json


def _decode_sse_data(raw: str):
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


def collect_sse(lines) -> dict:
    """把 SSE 行流整理成 answer / refs / usage / errors。"""
    answer_parts: list[str] = []
    refs: dict[str, dict] = {}
    usage: dict | None = None
    errors: list[str] = []
    event_name: str | None = None
    data_lines: list[str] = []

    def handle() -> bool:
        nonlocal usage
        payload = _decode_sse_data("\n".join(data_lines)) if data_lines else None
        if event_name == "message" and payload is not None:
            answer_parts.append(payload if isinstance(payload, str) else str(payload))
        elif event_name == "additional_info" and isinstance(payload, dict):
            for ref_id, item in payload.items():
                if isinstance(item, dict):
                    refs[str(ref_id)] = {
                        **item,
                        "refId": item.get("refId", str(ref_id)),
                    }
        elif event_name == "usage" and isinstance(payload, dict):
            usage = payload
        elif event_name == "error":
            errors.append(str(payload))
        return event_name == "done"

    for raw_line in lines:
        line = raw_line.rstrip("\r")
        if line == "":
            if event_name is not None or data_lines:
                if handle():
                    break
            event_name = None
            data_lines = []
            continue
        if line.startswith("event:"):
            event_name = line[len("event:"):].strip()
        elif line.startswith("data:"):
            value = line[len("data:"):]
            if value.startswith(" "):
                value = value[1:]
            data_lines.append(value)
    else:
        if event_name is not None or data_lines:
            handle()

    return {
        "answer": "".join(answer_parts),
        "refs": refs,
        "usage": usage,
        "errors": errors,
    }


def login(client, username: str, password: str) -> dict[str, str]:
    csrf_response = client.get("/api/v1/auth/csrf")
    if csrf_response.status_code != 200:
        raise RuntimeError(f"CSRF 获取失败：HTTP {csrf_response.status_code}")
    try:
        csrf_token = csrf_response.json().get("csrf_token")
    except (ValueError, AttributeError):
        csrf_token = None
    csrf_token = csrf_token or client.cookies.get("wattsentry_csrf")
    if not csrf_token:
        raise RuntimeError("CSRF Token 缺失")

    headers = {"X-CSRF-Token": csrf_token}
    response = client.post(
        "/api/v1/auth/login",
        headers=headers,
        json={"username": username, "password": password},
    )
    if response.status_code != 200:
        detail = getattr(response, "text", "")[:200]
        raise RuntimeError(f"登录失败：HTTP {response.status_code} {detail}".strip())

    refreshed = getattr(response, "cookies", None)
    token = (
        refreshed.get("wattsentry_csrf") if refreshed is not None else None
    ) or client.cookies.get("wattsentry_csrf") or csrf_token
    return {"X-CSRF-Token": token}


def create_thread(client, headers: dict[str, str], title: str) -> str:
    response = client.post(
        "/api/v1/chat-threads",
        headers=headers,
        json={"title": title},
    )
    if response.status_code != 200:
        raise RuntimeError(f"创建会话失败：HTTP {response.status_code}")
    thread_id = response.json().get("id")
    if not thread_id:
        raise RuntimeError("创建会话响应缺少 id")
    return str(thread_id)


def collect_answer(
    client,
    headers: dict[str, str],
    thread_id: str,
    message: str,
    timeout,
) -> dict:
    with client.stream(
        "POST",
        "/api/v1/chat",
        headers=headers,
        json={"thread_id": thread_id, "message": message},
        timeout=timeout,
    ) as response:
        if response.status_code != 200:
            return {
                "answer": "",
                "refs": {},
                "usage": None,
                "errors": [f"HTTP {response.status_code}"],
            }
        return collect_sse(response.iter_lines())
