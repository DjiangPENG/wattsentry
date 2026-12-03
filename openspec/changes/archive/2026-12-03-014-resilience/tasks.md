# Tasks

## 1. 模型超时与重试配置

- [x] 1.1 在 `agent-service/app/core/config.py` 的 `LLMSettings` 增加 `base_url: str = Field(alias="BASE_URL", default="https://api.deepseek.com")`。验证：测试断言测试环境下 `settings.llm.base_url` 可读取，且默认值不改变现有配置
- [x] 1.2 修改 `agent-service/app/agents/advisor.py` 的 `init_chat_model`：增加 `base_url=settings.llm.base_url`、`timeout=60`、`max_retries=2`。验证：新增测试 monkeypatch `init_chat_model`，断言三个参数被原样传入
- [x] 1.3 确认 `rano_advisor.py` 已更名为 `advisor.py`，本次只修改后者；不改提示词、工具或路由。验证：`grep` 确认没有新增 `rano_advisor.py` 引用

## 2. 流内错误分类

- [x] 2.1 在 `agent-service/app/modules/chat/service.py` 顶部导入 `openai.APITimeoutError`，在通用 `except Exception` 之前增加 `except (APITimeoutError, TimeoutError)`：记录 warning，推送 `event: error`，`code=LLM_TIMEOUT`，使用统一信封并结束流。验证：新增 `tests/test_resilience.py`，Fake agent 分别抛 `TimeoutError` 与 `APITimeoutError`，断言只收到一个 `LLM_TIMEOUT` 错误事件且没有 `done`
- [x] 2.2 在 `method == "tools"` 分支中，当 trace 步骤为 `retrieve_document_chunks` 且 `status=="error"` 时，推送 `event: error`（`STREAM_ERROR`）并结束流；其他工具错误保持原行为。验证：Fake 流产生检索工具 error 事件，断言 `STREAM_ERROR` 且没有 `done`；非检索工具错误不触发该分支
- [x] 2.3 确认 `ApplicationError` 与其他未捕获异常仍走原分支。验证：现有错误信封测试通过，新增测试断言非超时异常不被归为 `LLM_TIMEOUT`
- [x] 2.4 在 `stream_chat` 开始前调用现有的 `_drop_orphan_tool_calls`，清理上次中断留下的孤立 tool_calls，避免恢复请求被模型 400 拒绝。验证：milvus_down 演练的恢复段能正常收到消息与 done

## 3. 慢模型服务

- [x] 3.1 新增 `agent-service/scripts/slow_llm.py`：FastAPI 应用，提供 `/health`、`POST /v1/chat/completions`、`POST /chat/completions`、`/v1/models`、`/models`；按 `--delay`（默认 90 秒）延迟响应，支持 JSON 与 SSE，记录请求日志。验证：新增 `tests/test_slow_llm.py`，用 `TestClient` 和 `delay=0` 断言 JSON 响应、SSE 响应与 health
- [x] 3.2 确认慢服务可独立启动：`.venv/bin/python -X utf8 scripts/slow_llm.py --port 8399 --delay 90`。验证：`curl /health` 返回 200，`curl -X POST /v1/chat/completions` 在延迟后返回兼容 JSON

## 4. 故障演练脚本

- [x] 4.1 新增 `agent-service/scripts/fault_drill.py` 的辅助能力：SSE 解析、错误码提取、尾部摘录、报告渲染；`--case llm_timeout|milvus_down`、独立端口、子进程启动/清理、自动注册/建会话/发聊天、恢复验证。验证：新增 `tests/test_fault_drill.py`，用样例 SSE 断言 `has_error`、`error_code`、尾部摘录与报告文本
- [x] 4.2 实现 `llm_timeout` 场景：启动慢服务与 `BASE_URL` 指向慢服务的故障后端，约 180 秒后记录 `LLM_TIMEOUT`；停止故障后端，启动正常后端复用同一登录会话验证恢复。验证：报告包含 `has_error=True`、`error_code=LLM_TIMEOUT`、耗时约 180 秒、恢复 `has_error=False`
- [x] 4.3 实现 `milvus_down` 场景：用不可达 `MILVUS_HOST/MILVUS_PORT` 启动故障后端，记录 `STREAM_ERROR` 与 `/health=200`；恢复后端复用同一登录会话验证聊天正常。验证：报告包含 `has_error=True`、`error_code=STREAM_ERROR`、health 200、恢复成功

## 5. 集成验收

- [x] 5.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：现有 159 个用例加新增用例全部通过
- [x] 5.2 运行 `cd agent-service && .venv/bin/python -X utf8 scripts/fault_drill.py --case llm_timeout`。验证：约 3 分钟返回 0，生成 `reports/fault_llm_timeout.txt`，报告为 PASS
- [x] 5.3 运行 `cd agent-service && .venv/bin/python -X utf8 scripts/fault_drill.py --case milvus_down`。验证：返回 0，生成 `reports/fault_milvus_down.txt`，报告为 PASS，故障后端 `/health` 为 200
- [x] 5.4 人工/脚本确认恢复后聊天正常：两个报告中的恢复段均为 `has_error=False` 且收到消息或 `[DONE]`。验证：报告内容与预期一致
- [x] 5.5 运行 `openspec validate 014-resilience --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 演练需要 Postgres、Milvus 与真实 LLM 配置；若环境不可用，报告会记录恢复失败并返回非零。
- 演练进程必须全部停止，不留下占用 8311/8312/8399 的后台进程。
