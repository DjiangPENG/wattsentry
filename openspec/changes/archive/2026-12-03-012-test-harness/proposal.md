# Proposal

## Why

`app/rag/runtime.py` 在 import 时就加载 HuggingFace 向量模型、创建 Milvus 客户端和 `RAGPipeline`；`app/agents/intent_router.py` 也在 import 时构造 `IntentRouter`。因此测试只要碰到这些模块就需要外部依赖，`import app.main` 也无法在未启动 Milvus 的环境中安全完成。同时鉴权链路目前没有测试，错误信封与懒加载资源缺少 Fake-first 的回归覆盖。

## What Changes

- **BREAKING**（仅内部模块 API）`app/rag/runtime.py` 改为懒加载：
  - 移除 import 时的 `embeddings`、`vector_store`、`rag_pipeline`、`retriever` 全局对象；
  - 新增 `get_rag()`，首次调用时创建并缓存向量模型、Milvus、Pipeline 与 Retriever；
  - `close_rag()` 仅在已初始化时释放资源，未初始化时安全返回。
- **BREAKING**（仅内部模块 API）`app/agents/intent_router.py` 移除模块级 `router`，新增 `get_router()` 懒加载单例。
- `app/agents/tools.py` 在检索工具内使用 `get_rag().retriever`，不再导入模块级 `retriever`。
- `app/main.py` 启动流程不再因 import `close_rag` 而初始化 RAG；关闭时只释放已使用的资源。
- `app/agents/orchestrator.py` 的唯一调用点改为 `get_router().route(...)`（属于 `get_router()` 迁移的必要调用方同步，行为不变）。
- 新增 Fake-first 测试：
  - getter 的使用/就绪：按需初始化、单例、未初始化 `close_rag()` 安全；
  - `import app.main` 在 Milvus 不可达时成功；
  - 鉴权：注册/登录/`/me`/CSRF 拒绝路径使用 Fake 会话与仓库，断言统一错误信封；
  - 沿用现有错误信封测试并补充与懒加载相关的断言。
- 说明：仓库当前没有 `/usage` 或 `/ready` 接口；本变更按已确认口径把 “usage/ready” 解释为懒加载 getter 的按需使用与就绪测试。
- 不改检索逻辑、检索结果结构、HTTP 接口返回结构、数据库或 Milvus 数据。

## Capabilities

### New Capabilities

- `test-harness`: 外部依赖懒加载、资源关闭语义，以及不依赖真实 Milvus/Postgres/LLM 的 Fake-first 测试约束。

### Modified Capabilities

无。`retrieval-fusion`、`retrieval-assembly`、`error-envelope`、`user-auth` 的行为要求不变；本次只改变资源初始化时机与测试覆盖。

## Impact

- 代码：`agent-service/app/rag/runtime.py`、`app/agents/intent_router.py`、`app/agents/tools.py`、`app/main.py`、`app/agents/orchestrator.py`（一行调用方同步）、`agent-service/tests/`。
- 调用方：`app/agents/tools.py` 与 `app/agents/orchestrator.py` 是 `retriever`/`router` 模块级对象的仅有两个使用点。
- 启动行为：应用启动不再加载向量模型；首次检索时承担该延迟。
- 测试：测试仍不连数据库、不调模型、不读取 `.env`，并新增无 Milvus 的 import 冒烟与鉴权 Fake 测试。
- 验收：不启动 Milvus 也能 `import app.main`；现有测试（当前为 114 passed，原需求中的 91 已随 011 增长）加新增测试全部通过。

## 验收口径

- `RAG_EMBEDDING_DEVICE=cpu`、`MILVUS_HOST` 指向不可达地址时，`python -c "import app.main"` 成功退出。
- `get_rag()`/`get_router()` 首次调用才构造依赖，重复调用返回同一实例。
- `close_rag()` 在未初始化时无异常；初始化后调用会关闭资源，再次 `get_rag()` 可重新创建。
- 鉴权测试使用 Fake 仓库/会话，覆盖成功登录/注册、错误密码、缺少会话与 CSRF 拒绝，并断言错误信封三字段。
- `cd agent-service && .venv/bin/python -X utf8 -m pytest -q` 全部通过。
