# Tasks

## 1. RAG 运行时懒加载

- [x] 1.1 重写 `agent-service/app/rag/runtime.py`：新增 `RAGRuntime`（`embeddings`/`vector_store`/`pipeline`/`retriever`/`close()`）、`get_rag()` 双检锁单例与 `close_rag()`；删除 import 时的全局对象与副作用，更新 `__all__`。验证：新增 `tests/test_lazy_runtime.py`，用 Fake 构造函数断言首次 `get_rag()` 才创建、重复调用返回同一实例
- [x] 1.2 实现 `close_rag()` 的未初始化 no-op、先置空再关闭、关闭后可重建。验证：测试断言从未初始化时调用无异常；初始化后调用会执行 `close()`，再次 `get_rag()` 创建新实例

## 2. 意图路由 getter

- [x] 2.1 修改 `agent-service/app/agents/intent_router.py`：删除模块级 `router = IntentRouter()`，新增 `get_router()` 双检锁单例，保留规则函数不变。验证：新增 `tests/test_lazy_intent_router.py`，monkeypatch `IntentRouter` 为 Fake，断言 import 后未构造、首次 `get_router()` 才构造且重复调用同实例
- [x] 2.2 修改 `agent-service/app/agents/orchestrator.py`：导入改为 `get_router`，`route_node` 内调用 `get_router().route(...)`。验证：测试 monkeypatch `orchestrator.get_router`，调用 `route_node` 断言使用 getter 且原有路由结果不变

## 3. 工具与启动代码改用 getter

- [x] 3.1 修改 `agent-service/app/agents/tools.py` 的 `retrieve_document_chunks`：函数内改为 `from app.rag.runtime import get_rag`，使用 `get_rag().retriever.retrieve_assembled(...)`。验证：现有检索相关测试通过，且 `grep` 确认不再导入模块级 `retriever`
- [x] 3.2 修改 `agent-service/app/main.py` lifespan：保持函数级 `close_rag` 导入，移除“导入模块就会初始化”的注释，确认启动不预热 RAG、关闭时仅释放已使用资源。验证：测试用 Fake 记录构造次数，执行 lifespan 的启动/关闭后构造次数为 0
- [x] 3.3 新增无 Milvus 的 import 冒烟测试：子进程执行 `python -c "import app.main"`，设置不可达 `MILVUS_HOST`、`HF_HUB_OFFLINE=1`、`RAG_EMBEDDING_DEVICE=cpu` 与最小必需配置。验证：子进程退出码为 0，且不产生连接超时

## 4. 鉴权 Fake-first 测试

- [x] 4.1 在 `agent-service/tests/` 新增 Fake 基础设施：FakeSession（`begin()` 异步上下文、`add()`）、FakeUserRepository，以及 `/me` 依赖所需的 Fake 会话工厂。验证：测试中无真实 Postgres/Milvus 连接，`conftest.py` 的 `block_network` 保持生效
- [x] 4.2 新增 `tests/test_auth_fake.py`：用最小 FastAPI 挂载 `auth_router` 并覆盖依赖，覆盖注册成功、错误密码登录 401、缺少会话访问 `/me` 401、缺少 CSRF 的 POST 403；每个错误响应断言 `{code, message, request_id}` 三字段。验证：`pytest tests/test_auth_fake.py -q` 全部通过
- [x] 4.3 确认错误信封覆盖仍完整：现有 `tests/test_error_envelope.py` 与新增鉴权错误断言共同覆盖 422/404/500/401/403。验证：`pytest tests/test_error_envelope.py tests/test_auth_fake.py -q` 全部通过

## 5. 集成验收

- [x] 5.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：现有基线（当前 114 passed，原需求中的 91 已随 011 增长）加新增用例全部通过
- [x] 5.2 在不启动 Milvus 的环境重复 import 冒烟与全量测试。验证：`import app.main` 成功，pytest 不产生真实网络/数据库连接错误
- [x] 5.3 运行 `openspec validate 012-test-harness --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 若后续新增 `/usage` 或 `/ready` 接口，再补充对应行为测试。
