# Tasks

## 1. 测试环境与隔离

- [x] 1.1 在 `agent-service/` 下用 `uv pip install --python .venv/bin/python pytest` 把 pytest 装入现有虚拟环境（不修改 `pyproject.toml`），验证：`.venv/bin/python -m pytest --version` 输出版本号
- [x] 1.2 新增 `agent-service/tests/conftest.py`：导入 `app` 前把 `DotEnvSettingsSource._read_env_files` 补丁为返回 `{}`，注入 `APP_NAME`、`DEEPSEEK_API_KEY`、`JWT_SECRET`、`MINERU_TOKEN`、`CHAT_MODEL`、`DB_*` 等假环境变量，并加 autouse fixture 拦截 `socket.socket.connect`/`socket.create_connection`；新增 `tests/test_environment.py` 断言 `settings.app.name`、`settings.llm.chat_model`、`settings.db.host` 等于假值，验证：该测试文件全绿，且故意调用 `socket.create_connection` 的临时用例按预期报错（验证后删除临时用例）
- [x] 1.3 验证测试不依赖 `.env`：运行 `env -i PATH="$PATH" HOME="$HOME" .venv/bin/python -m pytest -q`，验证：在全绿结果中不含任何因缺少配置或尝试联网导致的错误

## 2. RAG 切分与章节路径

- [x] 2.1 新增 `tests/test_rag_pipeline_chunk.py`，用 monkeypatch 替换 `app.rag.pipeline.init_chat_model` 后构造真实 `RAGPipeline`，覆盖按 `#/##/###/####` 分层切分父块，验证：父块数量、`section_path` 等于层级标题列表、父块正文不含标题（`strip_headers=True`）
- [x] 2.2 在同一文件覆盖子块：`parent_id`/`doc_id` 元数据、子块正文以 `"\n".join(section_path) + "\n"` 开头、长章节按 `chunk_size=500` 切成多块，验证：逐个子块断言路径前缀，且去掉前缀后的正文长度不超过 500
- [x] 2.3 在同一文件覆盖无标题 Markdown 的边界行为（单个父块、`section_path=[]`、子块正文以 `"\n"` 开头），验证：断言与当前实现一致，防止拼接逻辑被无意改动
- [x] 2.4 新增 `tests/test_rag_pipeline_images.py` 覆盖 `_rewrite_image_links` 与 `_count_image_refs`，验证：`images/xxx.png` 被改写为 `/api/v1/documents/{doc_id}/assets/{name}`、未知图片保持原样、计数与实际图片引用数一致

## 3. orchestrator 节点

- [x] 3.1 新增 `tests/test_orchestrator_nodes.py`，覆盖 `_sanitize_reason` 五个意图替换与混合字符串，验证：内部标识全部变为「闲聊/推荐方案/运维工单/转人工/兜底」
- [x] 3.2 在同一文件 monkeypatch `orchestrator.get_stream_writer` 为捕获函数，调用 `_emit_intent_trace`，验证：trace 载荷包含 `type=trace`、`id=intent`、`kind=intent`、`title=意图识别 · <标签>`、`status=done`、脱敏后的 `reason` 和 `durationMs`
- [x] 3.3 在同一文件覆盖 `find_previous_ai_message`：正常返回上一条 AI、跳过带 `tool_calls` 的 AI、跳过空文本 AI、排除最后一条消息、无可用消息返回空串，验证：每个用例断言返回文本
- [x] 3.4 在同一文件覆盖 `chitchat_node`、`recommendation_node`、`ticket_node`、`human_handoff_node`、`fallback_node`，验证：均返回单条 `AIMessage` 且文本符合当前固定回复
- [x] 3.5 在同一文件覆盖 `route_node` 两个分支：monkeypatch `router.route` 返回字符串时跳 `END`、写入 `active_workflow=chitchat` 并保留 `previous_workflow`；返回 `RouteResult` 时 `goto=result.intent` 且不发消息；同时断言传给 `router.route` 的上下文包含上轮工作流与上轮 AI 回复，验证：`Command.goto`、`Command.update` 与 trace 捕获结果

## 4. 引用编号、意图规则与状态合并

- [x] 4.1 新增 `tests/test_chat_source_numbering.py` 覆盖 `_merge_new_sources`，验证：首次检索编号从 1 连续分配、重复 `refId` 不重复编号、第二批来源编号从已有序号继续、非 dict 项被跳过、只返回本批新增来源
- [x] 4.2 在同一文件覆盖 `_sorted_ids`、`_format_doc_ids`、`_render_tool_data`、`_summarize_tool_output`、`_normalize_tool_output`，验证：数字 id 排序与去重、超过 6 个 id 以「 等」截断、来源块格式 `[ref-xxx] 文档 N · 名称 · 章 / 节`、检索摘要为「检索到 N 段原文（文档 …）」、错误提示判定与 `ToolMessage` 解包
- [x] 4.3 新增 `tests/test_intent_router_rules.py` 覆盖 `normalize_message`、`match_social_intent`、`response_by_social_intent`，验证：去空白/标点/大小写后匹配问候、感谢、告别，`谢谢你帮我查工单` 不被误判为寒暄，未知输入返回 `None`
- [x] 4.4 新增 `tests/test_agent_schemas_merge.py` 覆盖 `merge_additional_info` 与 `merge_trace_info`，验证：左侧为空时返回右侧、同 key 右侧覆盖、不同 key 合并保留、空右侧不修改左侧

## 5. 记录测试基线

- [x] 5.1 在 `agent-service/` 运行 `.venv/bin/python -m pytest -q`，记录实际通过用例数 N，新增 `agent-service/baseline/test-baseline.md`，写入执行命令、pytest 版本、Python 版本、N、覆盖文件清单与非目标，验证：文档中的 N 与 pytest 输出 `N passed` 一致

## 6. 变异验证

- [x] 6.1 把待变异文件（`app/rag/pipeline.py`、`app/agents/orchestrator.py`、`app/modules/chat/service.py`）复制到 `/tmp/000-test-baseline-backup/` 并记录 `sha256sum`，验证：备份文件 sha256 与原文件逐一致
- [x] 6.2 随机选择 3 处逻辑改坏（候选：子块路径前缀拼接、`_sanitize_reason` 替换、`find_previous_ai_message` 过滤、`_merge_new_sources` 编号或去重、`match_social_intent` 的 `fullmatch`），每处执行「改坏 → 跑 pytest 必须失败 → 从备份恢复 → sha256 校验 → 再跑 pytest 必须全绿」，验证：每次改坏至少 1 个用例失败且恢复后 `N passed`，把 3 次实验的改动点、失败用例数、恢复结果追加到 `baseline/test-baseline.md`
- [x] 6.3 最终再跑一次 `.venv/bin/python -m pytest -q` 并校验三个源文件 sha256，验证：全绿、sha256 与 6.1 记录一致、`git status --short` 未出现 `app/` 或 `pyproject.toml` 改动

## 7. 收尾校验

- [x] 7.1 运行 `openspec validate 000-test-baseline --strict`，并检查新增文件仅位于 `agent-service/tests/` 与 `agent-service/baseline/test-baseline.md`，验证：校验通过、无业务代码变更

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 归档后确认 `openspec list` 不再显示 `000-test-baseline`。
