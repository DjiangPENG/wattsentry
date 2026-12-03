# Design

## Context

- `app/rag/runtime.py` 在模块顶层调用 `build_embeddings()`、构造 `Milvus`、`RAGPipeline` 与 `ParentChunkRetriever`。因此任何 import 该模块的路径都会加载向量模型并创建 Milvus 客户端。
- `app/agents/intent_router.py` 在模块顶层执行 `router = IntentRouter()`，构造时调用 `init_chat_model`。
- `app/agents/tools.py` 在 `retrieve_document_chunks` 内延迟 `from app.rag.runtime import retriever`；`app/agents/orchestrator.py` 在模块顶层 `from .intent_router import router` 并调用 `router.route`。这两个是模块级对象的唯二使用点。
- `app/main.py` 的 lifespan 在启动时 `from app.rag.runtime import close_rag`，因此即使没有检索也会触发 RAG 初始化；关闭阶段无条件调用 `close_rag()`。
- 现有测试已覆盖检索融合/装配、意图规则、错误信封（011），但没有鉴权测试，也没有验证 import 不触碰外部依赖。
- 仓库没有 `/usage` 或 `/ready` 接口；经确认，“usage/ready” 指懒加载 getter 的按需使用与就绪测试。

## Goals / Non-Goals

**Goals:**

- 导入应用模块不加载向量模型、不创建 Milvus 客户端、不构造意图路由模型。
- 通过 `get_rag()` / `get_router()` 在首次使用时初始化并复用单例。
- 未发生检索时，关闭流程安全无副作用。
- 用 Fake 替身补齐错误信封、鉴权与 getter 使用/就绪测试。

**Non-Goals:**

- 不改检索、融合、装配算法或结果结构。
- 不改 HTTP 接口路径、请求/响应结构或错误信封。
- 不引入依赖注入框架、异步 getter 或新的测试框架。
- 不覆盖 `/usage`、`/ready` 等并不存在的接口。

## Decisions

### 1. `get_rag()` 返回显式的运行时聚合对象

在 `app/rag/runtime.py` 中定义 `RAGRuntime`（dataclass），持有 `embeddings`、`vector_store`、`pipeline`、`retriever`，并提供 `close()`。`get_rag()` 首次调用时按原顺序创建这些对象并缓存。

选择聚合对象而不是返回元组或继续暴露多个全局变量：调用方只需 `get_rag().retriever`，关闭逻辑也集中在一个对象上；同时避免新增多个 getter。

模块级 `rag_pipeline`、`retriever`、`embeddings`、`vector_store` 全部移除。`scripts/ingest_rag.py` 与 `eval/run_baseline.py` 自行构造 Pipeline/Retriever，不依赖这些全局对象，因此不受影响。

### 2. 同步双检锁单例

`get_rag()` 与 `get_router()` 都使用模块级 `_instance` 加 `threading.Lock` 的双检锁：

```python
def get_rag() -> RAGRuntime:
    global _runtime
    if _runtime is None:
        with _lock:
            if _runtime is None:
                _runtime = _build_runtime()
    return _runtime
```

初始化本身是同步且重的（模型加载、客户端构造），用同步锁即可；不要在锁内 `await`。首次检索会承担模型加载延迟，这是把启动成本移到实际使用点的直接代价。

### 3. `close_rag()` 先清空引用再关闭

```python
def close_rag() -> None:
    global _runtime
    with _lock:
        runtime, _runtime = _runtime, None
    if runtime is not None:
        runtime.close()
```

先置空再关闭：即使 `client.close()` 抛错，后续 `get_rag()` 也能重建；未初始化时直接返回，不 import 或构造任何依赖。关闭错误保持向上抛出，与现有行为一致。

### 4. 工具与启动代码改用 getter

- `retrieve_document_chunks` 内保留函数级导入：`from app.rag.runtime import get_rag`，然后 `get_rag().retriever.retrieve_assembled(...)`。函数级导入避免 `app.main` import 链提前加载 `langchain_milvus`/torch 模块。
- `app/main.py` lifespan 保持函数级 `from app.rag.runtime import close_rag`；现在该 import 不再初始化资源，`close_rag()` 在无检索时是 no-op。移除“导入模块就会初始化”的过时注释。
- 启动时不预热 RAG；`/health` 不依赖 RAG。

### 5. `get_router()` 与唯一调用方同步

`IntentRouter` 只在 `get_router()` 内构造。`app/agents/orchestrator.py` 改为 `from .intent_router import get_router`，在 `route_node` 中调用 `get_router().route(...)`。该文件不在原始“只动”清单中，但经确认是 `get_router()` 迁移的必要一行调用方同步，行为不变。

规则匹配函数（`normalize_message`、`match_social_intent`、`response_by_social_intent`）保持纯函数，现有 `test_intent_router_rules.py` 不受影响。

### 6. Fake-first 测试布局

- `tests/test_lazy_runtime.py`：
  - 通过 monkeypatch 替换 `runtime.build_embeddings`、`runtime.Milvus`、`runtime.RAGPipeline`、`runtime.ParentChunkRetriever` 为 Fake，重置 `runtime._runtime`；
  - 断言首次 `get_rag()` 才构造、重复调用同一实例、未初始化 `close_rag()` 无异常、关闭后重建；
  - 子进程执行 `python -c "import app.main"`，环境设置 `MILVUS_HOST` 为不可达地址、`HF_HUB_OFFLINE=1`、`RAG_EMBEDDING_DEVICE=cpu` 与测试用必需变量，断言退出码 0。
- `tests/test_lazy_intent_router.py`：
  - monkeypatch `intent_router.IntentRouter` 为 Fake，重置 `_router`，断言 `get_router()` 按需构造且单例；
  - monkeypatch `orchestrator.get_router`，调用 `route_node`，断言走 getter 且行为不变。
- `tests/test_auth_fake.py`：
  - 用最小 `FastAPI` 挂载 `auth_router`，`app.dependency_overrides[get_session]` 提供 FakeSession（`begin()` 返回异步上下文、`add()` 记录）；
  - monkeypatch `app.modules.auth.router.UserRepository` 为 FakeUserRepository；
  - monkeypatch `app.modules.auth.dependencies.AsyncSessionFactory` 与 `UserRepository`，覆盖 `/me` 的独立短会话；
  - 使用 `TestClient(base_url="https://testserver")` 与 CSRF Cookie/Header 覆盖注册、错误密码登录、缺少会话、缺少 CSRF，并断言 401/403 响应为 `{code, message, request_id}`。
- 现有 `tests/conftest.py` 的 `block_network` 继续拦截 socket 连接；新增测试不得绕过。

### 7. `usage/ready` 口径

经确认，本变更把 “usage/ready” 解释为：getter 被使用时才初始化（usage），以及 getter/关闭流程在无外部服务时可用（ready）。不新增 `/usage`、`/ready` 接口或相应测试。

## Risks / Trade-offs

- [首次检索承担模型加载延迟] → 这是把启动成本移到使用点的预期结果；`/health` 与普通接口不受影响。
- [同步 getter 在事件循环中阻塞] → 模型加载只发生一次；当前单进程开发/部署模型可接受，后续如需并发预热可再改异步 getter。
- [关闭时仍有检索在途] → 沿用现有进程关闭语义，不在本次引入引用计数或并发关闭协议。
- [测试重置模块级单例影响其他用例] → 每个用例在 `try/finally` 中保存/恢复 `_runtime`、`_router` 与 monkeypatch；import 冒烟用独立子进程，避免污染。
- [子进程测试依赖 Python 环境变量] → 显式传入最小必需配置与不可达 Milvus 地址，不读取 `.env`、不使用真实密钥。

## Migration Plan

- 无数据库或索引迁移。
- 内部导入 API 变化仅影响 `tools.py` 与 `orchestrator.py`，随本次一起修改；其他脚本自行构造 RAG 对象，不受影响。
- 回滚：还原 `runtime.py`、`intent_router.py`、`tools.py`、`main.py`、`orchestrator.py` 并删除新增测试即可，无持久化副作用。
