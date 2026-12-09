"""故障演练：llm_timeout / milvus_down。

用法（需要 Postgres、Milvus 与真实 LLM 配置）：
    .venv/bin/python scripts/fault_drill.py --case llm_timeout
    .venv/bin/python scripts/fault_drill.py --case milvus_down
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = PROJECT_ROOT / "reports"
PYTHON = sys.executable
HOST = "127.0.0.1"
SLOW_LLM_PORT = 8399
FAULT_PORT = 8311
RECOVERY_PORT = 8312
PASSWORD = secrets.token_urlsafe(16)
QUESTION = "液冷储能系统的冷却液液位低于 MIN 时应如何处理？"
RECOVERY_MESSAGE = "你好"
CSRF_COOKIE = "wattsentry_csrf"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log_path(name: str) -> Path:
    return Path("/tmp") / f"wattsentry_fault_{name}.log"


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError:
            return False
    return True


def _wait_health(base_url: str, timeout: float = 90.0) -> int:
    deadline = time.monotonic() + timeout
    last_error = "unknown"
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{base_url}/health", timeout=2.0)
            if response.status_code == 200:
                return 200
            last_error = f"status={response.status_code}"
        except httpx.HTTPError as exc:
            last_error = repr(exc)
        time.sleep(0.5)
    raise RuntimeError(f"{base_url} 健康检查超时: {last_error}")


def health_status(base_url: str) -> int | None:
    try:
        response = httpx.get(f"{base_url}/health", timeout=5.0)
        return response.status_code
    except httpx.HTTPError:
        return None


def _backend_env(overrides: dict[str, str]) -> dict[str, str]:
    env = os.environ.copy()
    # 恢复后端必须使用 .env 中的真实配置，而不是调用者 shell 里的覆盖值
    env.pop("BASE_URL", None)
    env.pop("MILVUS_HOST", None)
    env.pop("MILVUS_PORT", None)
    env.update(
        {
            "APP_HOST": HOST,
            "APP_DEBUG": "false",
            "COOKIE_SECURE": "false",
            "RAG_EMBEDDING_DEVICE": "cpu",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        }
    )
    env.update(overrides)
    return env


def _start_process(
    cmd: list[str],
    env: dict[str, str],
    log_name: str,
) -> tuple[subprocess.Popen, object]:
    log_path = _log_path(log_name)
    log_file = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    return proc, log_file


def _stop_process(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def _start_backend(
    port: int,
    overrides: dict[str, str],
    log_name: str,
) -> tuple[subprocess.Popen, object]:
    env = _backend_env(overrides)
    env["APP_PORT"] = str(port)
    cmd = [
        PYTHON,
        "-X",
        "utf8",
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        HOST,
        "--port",
        str(port),
        "--lifespan",
        "on",
    ]
    return _start_process(cmd, env, log_name)


def _start_slow_llm(delay: float) -> tuple[subprocess.Popen, object]:
    cmd = [
        PYTHON,
        "-X",
        "utf8",
        str(PROJECT_ROOT / "scripts" / "slow_llm.py"),
        "--host",
        HOST,
        "--port",
        str(SLOW_LLM_PORT),
        "--delay",
        str(delay),
    ]
    return _start_process(cmd, os.environ.copy(), "slow_llm")


def _csrf(client: httpx.Client) -> str:
    token = client.cookies.get(CSRF_COOKIE)
    if token:
        return token
    response = client.get("/api/v1/auth/csrf")
    response.raise_for_status()
    return client.cookies.get(CSRF_COOKIE) or response.json()["csrf_token"]


def _auth_headers(client: httpx.Client) -> dict[str, str]:
    return {"X-CSRF-Token": _csrf(client)}


def _create_session(base_url: str) -> tuple[httpx.Client, str]:
    client = httpx.Client(
        base_url=base_url,
        timeout=30.0,
        follow_redirects=True,
    )
    _csrf(client)
    suffix = f"{int(time.time())}{os.getpid()}"
    username = f"fault_drill_{suffix}"
    response = client.post(
        "/api/v1/auth/register",
        headers=_auth_headers(client),
        json={
            "username": username,
            "email": f"{username}@example.com",
            "display_name": username,
            "password": PASSWORD,
        },
    )
    if response.status_code != 201:
        raise RuntimeError(
            f"注册失败: {response.status_code} {response.text[:200]}"
        )

    response = client.post(
        "/api/v1/chat-threads",
        headers=_auth_headers(client),
        json={"title": "故障演练"},
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"创建会话失败: {response.status_code} {response.text[:200]}"
        )
    return client, response.json()["id"]


def parse_sse_block(block: str) -> tuple[str | None, str | None]:
    event = None
    data_lines: list[str] = []
    for line in block.splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    return event, "\n".join(data_lines) if data_lines else None


def summarize_stream(raw_lines) -> dict:
    blocks: list[str] = []
    current: list[str] = []
    for line in raw_lines:
        if line == "":
            if current:
                blocks.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        blocks.append("\n".join(current))

    events: list[tuple[str, str | None]] = []
    for block in blocks:
        event, data = parse_sse_block(block)
        if event:
            events.append((event, data))

    error_code = None
    for event, data in events:
        if event != "error" or not data:
            continue
        try:
            parsed = json.loads(data)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            error_code = parsed.get("code")
        break

    names = [event for event, _ in events]
    return {
        "events": names,
        "has_error": "error" in names,
        "has_message": "message" in names,
        "done": "done" in names,
        "error_code": error_code,
        "tail": "\n".join(list(raw_lines)[-40:]),
    }


def stream_chat(
    client: httpx.Client,
    thread_id: str,
    message: str,
    timeout: float,
) -> dict:
    started = time.perf_counter()
    raw_lines: deque[str] = deque(maxlen=120)
    status_code = None
    timed_out = False
    transport_error = None

    try:
        with client.stream(
            "POST",
            "/api/v1/chat",
            headers=_auth_headers(client),
            json={"thread_id": thread_id, "message": message},
            timeout=httpx.Timeout(timeout, connect=10.0),
        ) as response:
            status_code = response.status_code
            current: list[str] = []
            for line in response.iter_lines():
                raw_lines.append(line)
                if line == "":
                    block = "\n".join(current)
                    current = []
                    event, _ = parse_sse_block(block)
                    if event in ("error", "done"):
                        break
                else:
                    current.append(line)
    except httpx.TimeoutException as exc:
        timed_out = True
        transport_error = repr(exc)
    except httpx.HTTPError as exc:
        transport_error = repr(exc)

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    summary = summarize_stream(raw_lines)
    summary.update(
        {
            "status_code": status_code,
            "elapsed_ms": elapsed_ms,
            "timed_out": timed_out,
            "transport_error": transport_error,
        }
    )
    return summary


def _empty_result() -> dict:
    return {
        "events": [],
        "has_error": False,
        "has_message": False,
        "done": False,
        "error_code": None,
        "tail": "",
        "status_code": None,
        "elapsed_ms": None,
        "timed_out": False,
        "transport_error": None,
    }


def render_report(case: str, data: dict) -> str:
    fault = data["fault"]
    recovery = data["recovery"]
    lines = [
        f"case: {case}",
        f"generated_at: {data['generated_at']}",
        f"fault_backend: {data['fault_backend']}",
        f"fault_health: {data['fault_health']}",
        f"chat_status_code: {fault['status_code']}",
        f"has_error: {fault['has_error']}",
        f"error_code: {fault['error_code']}",
        f"elapsed_ms: {fault['elapsed_ms']}",
        f"timed_out: {fault['timed_out']}",
        f"transport_error: {fault['transport_error']}",
        "tail:",
        fault["tail"] or "(empty)",
        "",
        f"recovery_backend: {data['recovery_backend']}",
        f"recovery_health: {data['recovery_health']}",
        f"recovery_status_code: {recovery['status_code']}",
        f"recovery_has_error: {recovery['has_error']}",
        f"recovery_done: {recovery['done']}",
        f"recovery_has_message: {recovery['has_message']}",
        f"recovery_elapsed_ms: {recovery['elapsed_ms']}",
        f"result: {'PASS' if data['passed'] else 'FAIL'}",
        f"reasons: {', '.join(data['reasons']) or '无'}",
    ]
    return "\n".join(lines) + "\n"


def _check_ports(case: str) -> None:
    ports = [FAULT_PORT, RECOVERY_PORT]
    if case == "llm_timeout":
        ports.append(SLOW_LLM_PORT)
    busy = [port for port in ports if not _port_free(port)]
    if busy:
        raise RuntimeError(f"端口被占用: {busy}")


def run_case(case: str) -> int:
    if case not in {"llm_timeout", "milvus_down"}:
        raise ValueError(f"未知 case: {case}")

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    _check_ports(case)

    slow_proc = slow_log = None
    fault_proc = fault_log = None
    recovery_proc = recovery_log = None
    client: httpx.Client | None = None
    fault = _empty_result()
    recovery = _empty_result()
    fault_health = None
    recovery_health = None
    fault_base = f"http://{HOST}:{FAULT_PORT}"
    recovery_base = f"http://{HOST}:{RECOVERY_PORT}"
    error = None

    try:
        if case == "llm_timeout":
            slow_proc, slow_log = _start_slow_llm(90)
            _wait_health(f"http://{HOST}:{SLOW_LLM_PORT}")
            overrides = {"BASE_URL": f"http://{HOST}:{SLOW_LLM_PORT}"}
        else:
            overrides = {"MILVUS_HOST": HOST, "MILVUS_PORT": "1"}

        fault_proc, fault_log = _start_backend(
            FAULT_PORT,
            overrides,
            f"{case}_fault_backend",
        )
        _wait_health(fault_base)
        fault_health = health_status(fault_base)

        client, thread_id = _create_session(fault_base)
        fault = stream_chat(
            client,
            thread_id,
            QUESTION,
            timeout=300.0 if case == "llm_timeout" else 180.0,
        )
        cookies = dict(client.cookies)
        client.close()
        client = None

        _stop_process(fault_proc)
        fault_proc = None

        recovery_proc, recovery_log = _start_backend(
            RECOVERY_PORT,
            {},
            f"{case}_recovery_backend",
        )
        _wait_health(recovery_base)
        recovery_health = health_status(recovery_base)

        recovery_client = httpx.Client(
            base_url=recovery_base,
            cookies=cookies,
            timeout=30.0,
            follow_redirects=True,
        )
        response = recovery_client.post(
            "/api/v1/chat-threads",
            headers=_auth_headers(recovery_client),
            json={"title": "故障恢复验证"},
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"创建恢复会话失败: {response.status_code} "
                f"{response.text[:200]}"
            )
        recovery_thread_id = response.json()["id"]
        recovery = stream_chat(
            recovery_client,
            recovery_thread_id,
            RECOVERY_MESSAGE,
            timeout=180.0,
        )
        recovery_client.close()
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        _stop_process(fault_proc)
        _stop_process(recovery_proc)
        _stop_process(slow_proc)
        if client is not None:
            client.close()
        for log in (fault_log, recovery_log, slow_log):
            if log is not None:
                log.close()

    reasons: list[str] = []
    if error:
        reasons.append(error)
    expected = "LLM_TIMEOUT" if case == "llm_timeout" else "STREAM_ERROR"
    if fault_health != 200:
        reasons.append(f"故障后端 health={fault_health}")
    if not fault["has_error"]:
        reasons.append("故障场景未出现 event: error")
    elif fault["error_code"] != expected:
        reasons.append(
            f"错误码 {fault['error_code']} != {expected}"
        )
    if fault["status_code"] != 200:
        reasons.append(f"聊天状态码 {fault['status_code']} != 200")
    if case == "llm_timeout" and (
        fault["elapsed_ms"] is None or fault["elapsed_ms"] < 150_000
    ):
        reasons.append(f"超时耗时 {fault['elapsed_ms']}ms < 150000ms")
    if recovery_health != 200:
        reasons.append(f"恢复后端 health={recovery_health}")
    if recovery["has_error"]:
        reasons.append("恢复场景仍出现 event: error")
    if not (recovery["done"] or recovery["has_message"]):
        reasons.append("恢复场景未收到消息或 done")

    passed = not reasons
    report_path = REPORTS_DIR / f"fault_{case}.txt"
    report_path.write_text(
        render_report(
            case,
            {
                "generated_at": _now(),
                "fault_backend": fault_base,
                "fault_health": fault_health,
                "fault": fault,
                "recovery_backend": recovery_base,
                "recovery_health": recovery_health,
                "recovery": recovery,
                "passed": passed,
                "reasons": reasons,
            },
        ),
        encoding="utf-8",
    )
    print(f"wrote {report_path}")
    print(f"result: {'PASS' if passed else 'FAIL'}")
    if reasons:
        for reason in reasons:
            print(f"  - {reason}")
    return 0 if passed else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        required=True,
        choices=["llm_timeout", "milvus_down"],
    )
    return parser.parse_args()


def main() -> int:
    return run_case(parse_args().case)


if __name__ == "__main__":
    raise SystemExit(main())
