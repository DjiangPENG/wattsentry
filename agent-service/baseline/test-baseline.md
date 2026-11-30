# agent-service 纯逻辑测试基线

- 基线日期：2026-11-30
- 通过用例数：**N = 77**
- Python：3.14.10
- pytest：9.2.0
- 虚拟环境：`agent-service/.venv`

## 执行方式

```bash
cd agent-service
.venv/bin/python -m pytest -q
```

结果：`77 passed`。

pytest 装入现有虚拟环境的方式（未修改 `pyproject.toml`）：

```bash
uv pip install --python .venv/bin/python pytest
```

不依赖 `.env` 的复验命令：

```bash
env -i PATH="$PATH" HOME="$HOME" .venv/bin/python -m pytest -q
```

结果同为 `77 passed`。

## 隔离保证

- `tests/conftest.py` 在导入 `app` 前禁用 pydantic-settings 的 dotenv 读取，并注入假环境变量。
- autouse fixture 拦截 `socket.socket.connect`、`socket.socket.connect_ex` 与 `socket.create_connection`，任何意外的数据库/模型/网络访问都会让用例失败。
- 不启动 PostgreSQL、Milvus 或模型服务，不写入 `data/`。

## 覆盖清单

| 测试文件 | 用例数 | 覆盖内容 |
| --- | ---: | --- |
| `tests/test_environment.py` | 1 | 假配置生效，证明测试不依赖 `.env` |
| `tests/test_rag_pipeline_chunk.py` | 4 | Markdown 父子块切分、`section_path` 层级、子块正文路径前缀、长章节切分、无标题边界 |
| `tests/test_rag_pipeline_images.py` | 3 | 图片链接改写为资源路由、未知图片保持原样、图片引用计数 |
| `tests/test_orchestrator_nodes.py` | 20 | 意图理由脱敏、意图 trace 载荷、上轮 AI 消息查找、五个工作流节点、`route_node` 两个分支与上下文拼接 |
| `tests/test_chat_source_numbering.py` | 16 | 来源合并去重与展示编号、文档 id 排序/摘要、引用来源渲染、工具输出解包与截断 |
| `tests/test_intent_router_rules.py` | 27 | 消息归一化、问候/感谢/告别规则匹配、固定回复映射 |
| `tests/test_agent_schemas_merge.py` | 6 | `additional_info` 与 `trace_info` 合并 reducer |

## 变异验证

随机抽取 3 处逻辑改坏（`printf 'A D F' | shuf -n 3` 得到 A/D/F）。每处均先 `cp` 备份、记录 sha256，改坏后运行测试，恢复后再运行测试并校验 sha256。

| 编号 | 文件与改动 | 改坏后的结果 | 恢复后结果 |
| --- | --- | --- | --- |
| A | `app/rag/pipeline.py`：子块章节前缀 `"\n".join(section_path)` 改为 `" / ".join(section_path)` | `1 failed, 76 passed`（`test_child_chunks_link_parent_and_prefix_section_path`） | sha256 OK，`77 passed` |
| D | `app/modules/chat/service.py`：来源编号 `len(merged_sources) + 1` 改为 `len(merged_sources)` | `2 failed, 75 passed`（两个 `_merge_new_sources` 用例） | sha256 OK，`77 passed` |
| F | `app/agents/intent_router.py`：寒暄匹配 `re.fullmatch` 改为 `re.match` | 针对性运行 `tests/test_intent_router_rules.py`：`2 failed, 25 passed`（`谢谢你帮我查工单`、`好的` 被误判） | sha256 OK，全量 `77 passed` |

备份与校验和位于 `/tmp/000-test-baseline-backup/`；`sha256sum -c SHA256SUMS` 对四个源文件全部通过。

## 非目标

- 不覆盖 Router / Service / Repository 等依赖数据库或 HTTP 的代码。
- 不做端到端、并发、性能测试。
- 不验证模型输出质量或真实 LLM 路由结果。
- 不修改 `app/` 业务代码、`pyproject.toml`、CI 配置或前端。
