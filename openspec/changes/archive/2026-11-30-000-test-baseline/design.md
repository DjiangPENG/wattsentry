# Design

## Context

见 `proposal.md` 的 Why。影响实现的现状与约束：

- `agent-service` 是 uv 项目（Python 3.14.10，已有 `.venv`），目前没有 `tests/`，也未安装 pytest。
- `agent-service/` 在 git 中整体未被跟踪（仓库根为 `/home/deploy/projects`，状态为 `?? agent-service/`），因此变异实验不能依赖 `git checkout` 恢复文件。
- `app/core/config.py` 在 import 时立即实例化 `Settings()` 并从 `agent-service/.env` 读取配置；必需变量为 `APP_NAME`、`DEEPSEEK_API_KEY`、`JWT_SECRET`（≥32 字符）、`MINERU_TOKEN`。
- 被测模块 import 时有轻量副作用：`app/agents/intent_router.py` 在模块级构造 ChatModel 客户端（不发请求）；`app/infra/database.py` 构造异步 engine（不建立连接）。两者都不产生网络或数据库访问。
- 已实测的行为：`MarkdownHeaderTextSplitter` 的 metadata 值就是层级标题文本；子块正文会被前插 `"\n".join(section_path) + "\n"`；`get_stream_writer()` 在非 Graph 运行上下文会抛 `RuntimeError`。

## Goals / Non-Goals

**Goals:**

- 测试只依赖标准库、项目已有依赖和 pytest；不连 PostgreSQL/Milvus、不发起模型请求、不读取 `.env`、不写 `data/` 或日志文件。
- 断言足以在目标逻辑被改坏时失败，可支撑 3 处随机变异的「改坏必红、恢复必绿」验收。
- 一条命令可复现：在 `agent-service/` 下运行 `pytest -q`。

**Non-Goals:**

- 不覆盖 router/service/repository 等需要数据库或 HTTP 的代码；不做端到端、并发、性能测试。
- 不修改 `app/` 业务代码、`pyproject.toml`、CI 配置或前端。
- 不测试 LLM 输出质量或真实模型路由结果。

## Decisions

1. **pytest + 同步测试函数，异步节点用 `asyncio.run` 驱动。**
   理由：异步节点（`chitchat_node` 等）没有 I/O，用 `asyncio.run` 即可覆盖，避免新增 `pytest-asyncio` 依赖。备选：引入 pytest-asyncio，但对本次基线没有额外收益。

2. **`tests/conftest.py` 在导入 `app` 之前隔离 `.env` 并注入假环境变量。**
   具体做三件事：把 `pydantic_settings.sources.DotEnvSettingsSource._read_env_files` 临时替换为返回 `{}`，彻底不打开 `.env`；设置 `APP_NAME`、`DEEPSEEK_API_KEY`、`JWT_SECRET`、`MINERU_TOKEN`、`CHAT_MODEL`、`DB_*` 等假值；再加一个 autouse fixture 把 `socket.socket.connect`、`socket.create_connection` 替换为直接抛错，任何意外网络/数据库/模型 HTTP 访问都会立即失败。理由：只覆盖环境变量时 pydantic-settings 仍会打开 `.env`；stub 整个 `app.core.config` 又会和 `app.infra.database` 的 import 期 engine 初始化耦合，更脆弱。已用 `env -i` 清空环境验证被测模块可全部导入。

3. **RAG 切分测试使用真实 `RAGPipeline.__init__`，只 monkeypatch `init_chat_model` 返回哑对象。**
   理由：这样测试使用的父块/子块分割器配置与生产同源，改坏 `__init__` 里的 `chunk_size`、`headers_to_split_on` 等也会变红。备选：`__new__` 后手工装配 splitter，虽然更快，但会绕过生产配置，失去这层保护。

4. **orchestrator 测试 monkeypatch 模块级 `router.route` 与 `get_stream_writer`。**
   `route_node` 的「返回 str 直接回复」和「返回 `RouteResult` 进入工作流」两个分支都覆盖；用捕获列表验证 trace 载荷。真实 `get_stream_writer()` 在非 Graph 上下文会抛 `RuntimeError`，必须替换。真实模型路由属于模型行为，不在纯逻辑基线范围内。

5. **引用编号测试聚焦服务端可观测逻辑。**
   覆盖 `_merge_new_sources`（去重、按到达顺序分配展示编号）、`_sorted_ids`、`_format_doc_ids`、`_render_tool_data`、`_summarize_tool_output`；不 mock 检索器去测 `retrieve_document_chunks`，避免把纯逻辑测试做成集成测试。`ref-xxx-001` 标识的生成在工具函数内部，本次以渲染/合并输入覆盖其消费侧。

6. **变异实验用文件备份恢复，不用 git。**
   实验前把目标文件复制到 `/tmp/000-test-baseline-backup/` 并记录 `sha256sum`；每次改坏 → 跑 pytest 期待红灯 → 从备份 `cp` 回复 → 校验 sha256 → 再跑全绿。原因见 Context：`agent-service/` 未被 git 跟踪。

7. **pytest 装入现有 `.venv`，不改 `pyproject.toml`。**
   遵守「只动 tests/」约束，执行 `uv pip install --python .venv/bin/python pytest`；实际版本与命令记录到 `baseline/test-baseline.md`，便于复现。

## Risks / Trade-offs

- [直接测试私有函数，未来重构会连带改测试] → 接受：基线目的就是锁定当前纯逻辑行为；重构时同步更新测试。
- [conftest 依赖 pydantic-settings 内部 API] → 当前锁定 2.16.2；即使补丁失效，假环境变量仍优先于 `.env`，可用「设置值等于假值」的断言兜底，并在 baseline 文档记录版本。
- [route_node 走了 monkeypatch，真实模型路由未覆盖] → 明确这是模型行为而非纯逻辑，记录为非目标。
- [未被 git 跟踪的仓库里变异实验可能残留改动] → 恢复后必须 `sha256sum -c` 与原始记录一致，并再跑一次全绿。
- [覆盖范围有限可能被误读为全项目有测试] → `baseline/test-baseline.md` 明确写出覆盖清单与非目标。

## Migration Plan

纯新增文件，无数据迁移。回滚方式：删除 `agent-service/tests/` 与 `agent-service/baseline/test-baseline.md`；如需要，执行 `uv pip uninstall pytest` 从 `.venv` 移除测试工具。不涉及线上部署。

## Open Questions

无。
