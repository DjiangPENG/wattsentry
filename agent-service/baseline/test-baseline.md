# agent-service 纯逻辑测试基线

- 基线日期：2026-12-07
- 通过用例数：**N = 244**
- Python：3.14.10
- pytest：9.2.0
- 虚拟环境：`agent-service/.venv`

## 执行方式

```bash
cd agent-service
.venv/bin/python -X utf8 -m pytest -q
```

结果：`244 passed`。N 的取值即以上命令输出中的通过数，与本节顶部的 `N = 244` 一致。

不依赖 `.env` 的复验命令：

```bash
env -i PATH="$PATH" HOME="$HOME" .venv/bin/python -X utf8 -m pytest -q
```

## 与教材基线的差异

教材的最小纯逻辑基线为 `37 passed`；本仓库在冻结后又合入了认证、邮件、上下文压缩、多概念检索、错误封装、用量控制等模块的测试，用例数扩展为 **244**。两者不是同一批用例：教材数字是最小可实现版本的基线，本仓库 N 是当前全量纯逻辑测试的通过数，本文件始终以当前命令的实际输出为准。

## 隔离保证

- `tests/conftest.py` 在导入 `app` 前禁用 pydantic-settings 的 dotenv 读取，并注入假环境变量。
- autouse fixture 拦截 `socket.socket.connect`、`socket.socket.connect_ex` 与 `socket.create_connection`，任何意外的数据库/模型/网络访问都会让用例失败。
- 不启动 PostgreSQL、Milvus 或模型服务，不写入 `data/`。

## 覆盖清单

| 测试文件 | 用例数 | 覆盖内容 |
| --- | ---: | --- |
| `tests/test_agent_schemas_merge.py` | 6 | `additional_info` 与 `trace_info` 合并 reducer |
| `tests/test_auth_fake.py` | 31 | 注册/登录/令牌/邮箱验证与密码重置的隔离路径 |
| `tests/test_chat_source_numbering.py` | 16 | 来源合并去重与展示编号、引用来源渲染、工具输出截断 |
| `tests/test_context_summarization.py` | 7 | 上下文压缩阈值、摘要保留关键事实、手动压缩 |
| `tests/test_deep_agent.py` | 14 | Deep Agent 编排与工具调用 |
| `tests/test_email_service.py` | 9 | 邮件验证与密码重置接口 |
| `tests/test_environment.py` | 1 | 假配置生效，证明测试不依赖 `.env` |
| `tests/test_error_envelope.py` | 16 | 统一错误响应封装 |
| `tests/test_fault_drill.py` | 4 | 故障演练流程 |
| `tests/test_intent_router_rules.py` | 27 | 消息归一化、问候/感谢/告别规则匹配、固定回复映射 |
| `tests/test_lazy_intent_router.py` | 3 | 意图路由延迟加载 |
| `tests/test_lazy_runtime.py` | 5 | 运行时延迟初始化 |
| `tests/test_multi_concept_eval.py` | 7 | 多概念评测拆分与覆盖统计 |
| `tests/test_orchestrator_nodes.py` | 20 | 意图理由脱敏、trace 载荷、五个工作流节点、`route_node` |
| `tests/test_query_concepts.py` | 15 | 查询概念拆分 |
| `tests/test_rag_assembly.py` | 7 | 上下文装配与 token 预算 |
| `tests/test_rag_fusion.py` | 14 | dense/sparse 召回、RRF 融合、function 模式默认路径 |
| `tests/test_rag_pipeline_chunk.py` | 4 | Markdown 父子块切分、`section_path` 层级、子块路径前缀 |
| `tests/test_rag_pipeline_images.py` | 3 | 图片链接改写为资源路由、图片引用计数 |
| `tests/test_resilience.py` | 7 | 瞬时失败重试与降级 |
| `tests/test_retriever_multi_concept.py` | 8 | 概念并发检索、保底覆盖与顺序分 |
| `tests/test_slow_llm.py` | 4 | 慢模型超时与取消 |
| `tests/test_token_repository.py` | 1 | token 仓储 |
| `tests/test_tool_concurrency.py` | 2 | 工具并发执行 |
| `tests/test_usage_ready.py` | 13 | 用量字段、429 限流、`/ready` 与 `/health` 行为 |
| **合计** | **244** | |

## 历史变异验证（N = 77 时期）

以下记录来自 2026-11-30 的 77 用例基线，用于说明测试能发现逻辑改坏；当前 244 基线未重做该实验。

随机抽取 3 处逻辑改坏（`printf 'A D F' | shuf -n 3` 得到 A/D/F）。每处均先 `cp` 备份、记录 sha256，改坏后运行测试，恢复后再运行测试并校验 sha256。

| 编号 | 文件与改动 | 改坏后的结果 | 恢复后结果 |
| --- | --- | --- | --- |
| A | `app/rag/pipeline.py`：子块章节前缀 `"\n".join(section_path)` 改为 `" / ".join(section_path)` | `1 failed, 76 passed` | sha256 OK，`77 passed` |
| D | `app/modules/chat/service.py`：来源编号 `len(merged_sources) + 1` 改为 `len(merged_sources)` | `2 failed, 75 passed` | sha256 OK，`77 passed` |
| F | `app/agents/intent_router.py`：寒暄匹配 `re.fullmatch` 改为 `re.match` | 针对性运行 2 failed | sha256 OK，全量 `77 passed` |

## 非目标

- 不覆盖 Router / Service / Repository 等依赖数据库或 HTTP 的代码。
- 不做端到端、并发、性能测试。
- 不验证模型输出质量或真实 LLM 路由结果。
- 不修改 `app/` 业务代码、`pyproject.toml`、CI 配置或前端。
