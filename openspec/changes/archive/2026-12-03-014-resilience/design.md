# Design

## Context

- `app/agents/advisor.py`（需求中的 `rano_advisor.py`，010 已改名）的 `init_chat_model` 只传了 model、api_key 与 extra_body，没有 `base_url`/`timeout`/`max_retries`。
- `LLMSettings` 目前没有 `base_url` 字段，但 `.env` 与 `.env.example` 已有 `BASE_URL=https://api.deepseek.com`；用户已确认在 `app/core/config.py` 增加该字段。
- `chat/service.py` 的流内错误处理只有 `ApplicationError` 与通用 `Exception` 两个分支；模型超时会落入通用分支并返回 `STREAM_ERROR`。
- `retrieve_document_chunks` 在内部捕获 Milvus 连接/超时异常并返回 `RAG_ERROR_MESSAGE` 或 `RAG_TIMEOUT_MESSAGE`，异常不会冒到 `stream_chat`；用户已确认把检索工具错误转为流级 `STREAM_ERROR`。
- `agent-service/reports/` 目录已存在但为空；本次写入两份演练记录。
- `ChatDeepSeek` 接受 `base_url`、`timeout`、`max_retries` 参数；`init_chat_model` 会把这些参数传给模型类。

## Goals / Non-Goals

**Goals:**

- 上游模型持续不响应时，约 3 分钟内以 `LLM_TIMEOUT` 明确结束 SSE 流。
- Milvus 不可用时，以 `STREAM_ERROR` 结束 SSE 流，同时 `/health` 保持 200。
- 故障演练可一键复现、记录并验证恢复。

**Non-Goals:**

- 不改检索逻辑、路由、前端或数据库表。
- 不引入新的重试框架、熔断器或模型供应商。
- 不自动停止/重启共享的 `rano-milvus`；milvus_down 通过不可达端口模拟。
- 不把演练进程或临时日志提交到仓库（只提交两份报告）。

## Decisions

### 1. 配置层补 `base_url`

`LLMSettings` 增加：

```python
base_url: str = Field(alias="BASE_URL", default="https://api.deepseek.com")
```

`.env` 已提供 `BASE_URL`，因此正常启动行为不变；演练时通过子进程环境变量覆盖为慢服务地址。已确认这是本次唯一超出原始文件清单的改动。

### 2. 方案 Agent 的超时与重试

`init_advisor` 中：

```python
model = init_chat_model(
    ...,
    base_url=settings.llm.base_url,
    timeout=60,
    max_retries=2,
    ...,
)
```

`ChatDeepSeek` 的 `max_retries=2` 表示首次请求外最多重试 2 次；每次 60 秒超时，总计约 180 秒，对应验收的“约 3 分钟”。

### 3. 流内超时分支

在 `chat/service.py` 顶部导入 `openai.APITimeoutError`，在通用 `except Exception` 之前增加：

```python
except (APITimeoutError, TimeoutError):
    logger.warning("流式对话模型响应超时")
    yield ServerSentEvent(
        data=error_envelope("LLM_TIMEOUT", LLM_TIMEOUT_MESSAGE),
        event="error",
    )
    return
except ApplicationError as exc:
    ...
except Exception:
    ...
```

`LLM_TIMEOUT_MESSAGE` 使用可直接展示的文案（例如“模型响应超时，请稍后重试。”）。超时分支必须在通用分支之前，避免被归为 `STREAM_ERROR`。

### 4. 检索工具错误转流级错误

`stream_chat` 的 `method == "tools"` 分支在产出 trace 事件后检查：

```python
if step.get("status") == "error" and step.get("toolName") == "retrieve_document_chunks":
    yield ServerSentEvent(
        data=error_envelope("STREAM_ERROR", STREAM_ERROR_MESSAGE),
        event="error",
    )
    return
```

为了让 `tool-finished` 事件也能带上工具名，`_trace_from_tool_event` 在缺少 started 记录时从事件数据读取 `tool_name`；正常路径已有 started 记录，行为不变。

该规则只针对检索工具；`query_candidate_documents`、`save_ops_plan` 的错误仍按原有方式让模型继续处理，避免改变其他工具语义。Milvus 故障时工具返回的错误文案会被 `_summarize_tool_output` 标记为 error，从而触发该分支。

### 5. 慢模型服务 `scripts/slow_llm.py`

使用 FastAPI + uvicorn，提供：

- `GET /health` → `{"status": "ok"}`；
- `POST /v1/chat/completions` 与 `POST /chat/completions`：先 `asyncio.sleep(delay)`（默认 90 秒），再按 `stream` 返回 OpenAI 兼容 JSON 或 SSE；
- `GET /v1/models`、`/models` 返回空列表，兼容客户端探测；
- 记录每个请求的路径与 `stream` 标志到 stdout。

延迟大于客户端 60 秒超时；客户端会重试 2 次，每次都被拖到超时。服务支持并发的多次尝试。

### 6. 故障演练 `scripts/fault_drill.py`

演练使用独立端口，避免影响正在运行的后端：

- 慢服务：`127.0.0.1:8399`；
- 故障后端：`127.0.0.1:8311`；
- 恢复后端：`127.0.0.1:8312`；
- 通过 `python -m uvicorn app.main:app --port ...` 启动，绕过 `app/main.py` 的实例锁。

环境覆盖：

- `llm_timeout`：`BASE_URL=http://127.0.0.1:8399`；
- `milvus_down`：`MILVUS_HOST=127.0.0.1`、`MILVUS_PORT=1`（不可达端口）；
- 两者都覆盖 `COOKIE_SECURE=false`，使 httpx 能在 HTTP 下携带会话 Cookie；其余配置继承 `.env`。

流程：

1. 启动慢服务（仅 llm_timeout）与故障后端，等待 `/health` 200。
2. 通过 `/api/v1/auth/csrf`、注册、创建 `/api/v1/chat-threads` 建立会话。
3. 向 `/api/v1/chat` 发送一个必须触发检索的问题，读取 SSE 直到 `event: error` 或 EOF；记录状态码、耗时、`has_error`、`error_code` 与尾部摘要。
4. 停止故障后端；启动正常后端（不覆盖 `BASE_URL`/`MILVUS_HOST`），复用同一登录会话（Cookie），新建一个恢复线程并发送一条简单消息；确认没有 error 事件且收到消息或 `[DONE]`。故障线程可能残留未完成的工具调用，新建线程可避免把故障现场的 checkpoint 混入恢复验证；生产代码仍会在每次聊天前清理孤立工具调用。
5. 写报告到 `reports/fault_llm_timeout.txt` / `fault_milvus_down.txt`，包含故障、健康检查、错误、尾部摘录、恢复结果与 PASS/FAIL。
6. `finally` 中终止所有子进程，并等待退出；失败时脚本返回非零。

报告只包含错误码、状态码、SSE 尾部与时间信息，不记录 Cookie、API Key 或请求头。

### 7. 测试

- `tests/test_resilience.py`：
  - Fake agent 抛 `TimeoutError` / `APITimeoutError`，断言 `LLM_TIMEOUT`；
  - Fake 流产生检索工具 error 事件，断言 `STREAM_ERROR` 且没有 `done`；
  - monkeypatch `init_chat_model`/`create_agent`，断言 `base_url`/`timeout`/`max_retries`；
  - 断言 `settings.llm.base_url` 读取配置。
- `tests/test_slow_llm.py`：用 `TestClient` 调用 `create_app(delay=0)`，断言 JSON 与 SSE 响应。
- `tests/test_fault_drill.py`：测试 SSE 解析、错误码提取、尾部摘要与报告渲染；不启动真实后端。
- 演练本身作为集成验收运行，不纳入 pytest。

## Risks / Trade-offs

- [演练约 3 分钟] → 仅集成验收执行；单测用 Fake 覆盖分类逻辑。
- [真实 LLM/Milvus 不可用导致恢复检查失败] → 报告记录恢复失败；脚本返回非零，便于人工判断环境问题。
- [独立端口被占用] → 启动前检查端口；端口冲突时报告并退出，不杀掉其他进程。
- [工具错误分支会提前结束流] → 仅限 `retrieve_document_chunks`；其他工具保持原行为。
- [慢服务路径与真实客户端不完全一致] → 同时注册 `/v1/chat/completions` 与 `/chat/completions`，并返回兼容的 JSON/SSE。
- [报告可能包含对话内容] → 尾部只保留错误信封与少量事件，不记录 Cookie/密钥；报告属于演练记录，可提交。

## Migration Plan

- 无数据库、索引或接口变更。
- `.env` 已含 `BASE_URL`；新增配置字段的默认值与现有 DeepSeek 地址一致，正常启动不受影响。
- 回滚：移除配置字段、advisor 参数、chat/service 两个分支与新增脚本/测试/报告即可。
