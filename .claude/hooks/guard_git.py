#!/usr/bin/env python3
"""PreToolUse guard：阻止用 --no-verify / -n 跳过提交门禁。"""

import json
import re
import shlex
import sys

GIT_COMMIT_OR_PUSH = re.compile(r"\bgit\b[^\n]*?\b(?:commit|push)\b")
ALLOWED_TOOLS = {"Bash", "PowerShell"}


def read_payload() -> dict:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def has_short_n(command: str) -> bool:
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    for token in tokens:
        if token.startswith("-") and not token.startswith("--") and "n" in token[1:]:
            return True
    return False


def main() -> int:
    payload = read_payload()
    if payload.get("tool_name") not in ALLOWED_TOOLS:
        return 0

    tool_input = payload.get("tool_input") or {}
    command = tool_input.get("command") or tool_input.get("command_line") or ""
    if not isinstance(command, str):
        return 0
    if not GIT_COMMIT_OR_PUSH.search(command):
        return 0
    if "--no-verify" not in command and not has_short_n(command):
        return 0

    print("门禁不能跳过，请正常提交。", file=sys.stderr)
    print(
        "替代做法：直接运行 git commit / git push，让 pre-commit 执行 pytest 与评测；"
        "失败时修复问题后重新提交。",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
