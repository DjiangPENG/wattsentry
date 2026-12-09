FROM swr.cn-north-4.myhuaweicloud.com/ddn-k8s/ghcr.io/astral-sh/uv:latest AS uvbin

FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_CONCURRENT_DOWNLOADS=2 \
    UV_HTTP_TIMEOUT=600 \
    LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S=300 \
    APP_HOST=0.0.0.0 \
    APP_PORT=8300

COPY --from=uvbin /uv /usr/local/bin/uv

WORKDIR /app/agent-service

COPY agent-service/pyproject.toml agent-service/uv.lock ./

# 国内直连清华 PyPI 下载大包会长时间无响应（实测卡到 10 分钟超时），
# 构建时只把 lock 里的下载主机换成阿里云镜像，版本与 sha256 完全不变。
# 需要换回时：--build-arg PYPI_MIRROR=https://pypi.tuna.tsinghua.edu.cn
ARG PYPI_MIRROR=https://mirrors.aliyun.com/pypi
RUN sed -i "s#https://pypi.tuna.tsinghua.edu.cn#${PYPI_MIRROR}#g" uv.lock

# 容器内跑 CPU 推理；pytorch.org 直连约 250KB/s，换成交大镜像（同一 wheel、同一 sha256，约 3MB/s）。
# 回退：--build-arg TORCH_INDEX=https://download.pytorch.org/whl/cpu
ARG TORCH_INDEX=https://mirror.sjtu.edu.cn/pytorch-wheels/cpu

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev \
      --no-install-package torch \
      --no-install-package triton \
      --no-install-package cuda-bindings \
      --no-install-package cuda-pathfinder \
      --no-install-package cuda-toolkit \
      --no-install-package nvidia-cublas-cu12 \
      --no-install-package nvidia-cuda-cupti-cu12 \
      --no-install-package nvidia-cuda-nvrtc-cu12 \
      --no-install-package nvidia-cuda-runtime-cu12 \
      --no-install-package nvidia-cudnn-cu12 \
      --no-install-package nvidia-cufft-cu12 \
      --no-install-package nvidia-cufile-cu12 \
      --no-install-package nvidia-curand-cu12 \
      --no-install-package nvidia-cusolver-cu12 \
      --no-install-package nvidia-cusparse-cu12 \
      --no-install-package nvidia-cusparselt-cu12 \
      --no-install-package nvidia-nccl-cu12 \
      --no-install-package nvidia-nvjitlink-cu12 \
      --no-install-package nvidia-nvshmem-cu12 \
      --no-install-package nvidia-nvtx-cu12 && \
    uv pip install --python .venv/bin/python --no-deps \
      --index-url "${TORCH_INDEX}" \
      "torch==2.11.0+cpu"

COPY agent-service/ ./

EXPOSE 8300

CMD [".venv/bin/python", "-X", "utf8", "-m", "app.main"]
