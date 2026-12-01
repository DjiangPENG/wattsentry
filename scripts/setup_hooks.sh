#!/usr/bin/env bash
set -euo pipefail

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

git config core.hooksPath .githooks
echo "core.hooksPath=$(git config --get core.hooksPath)"

if [ ! -x "$ROOT/agent-service/.venv/bin/python" ]; then
  echo "提示：未找到 agent-service/.venv/bin/python"
  echo "请先创建虚拟环境：cd agent-service && uv sync"
fi
