#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if ss -ltn | grep -q '127.0.0.1:8888'; then
  echo "Jupyter already listening on 127.0.0.1:8888"
  exit 0
fi

# token 暂时保留 rano-dev，避免已配置的 PyCharm 连接失效
JUPYTER_RUNTIME_DIR=$HOME/.jupyter-runtime-wattsentry \
  setsid nohup .venv/bin/python .venv/bin/jupyter-server \
  --no-browser --ip=127.0.0.1 --port=8888 --ServerApp.token=rano-dev \
  > /tmp/jupyter-wattsentry.log 2>&1 < /dev/null &

echo "Jupyter starting on http://127.0.0.1:8888/?token=rano-dev (log: /tmp/jupyter-wattsentry.log)"
