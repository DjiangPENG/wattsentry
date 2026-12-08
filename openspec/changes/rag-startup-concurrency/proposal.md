# Proposal

## Why

RAG runtime 目前完全懒加载：首个检索请求会在事件循环线程里同步加载 Qwen3-Embedding 模型，加载期间所有用户的请求（包括健康检查和登录）都被阻塞。并发检索时，多个请求会在默认线程池里同时执行 CPU 推理，而意图识别的同步模型调用又占用同一个线程池，导致线程超订、检索延迟随用户数非线性上升。

## What Changes

- 新增可选的启动后台预热（`RAG_WARMUP_ON_STARTUP`，默认关闭）：开启时不阻塞应用就绪，预热失败只记录日志；默认保持现有“启动不加载向量模型”的语义。
- 检索路径通过 `asyncio.to_thread` 获取 runtime，即使缓存未命中也不会阻塞事件循环。
- 为查询侧 embedding 增加并发上限（默认 2，可通过 `RAG_QUERY_CONCURRENCY` 配置），多概念并发检索同样受该上限约束。
- 意图识别改为异步模型调用，不再占用检索和文件操作共用的默认同步执行器。
- 开启预热时，应用关闭会取消未完成的预热任务并释放 RAG 资源。
- 保留默认懒加载与导入冒烟测试，补充可选预热、并发上限与异步路由的回归覆盖。

**Out of scope**：DeepAgents 文件系统隔离、多实例部署、Milvus 服务端查询并发、离线入库脚本的批处理策略。

## Capabilities

### New Capabilities

- `rag-query-capacity`: 定义 RAG 运行时的启动预热、检索路径的非阻塞初始化、查询 embedding 并发上限，以及意图识别与检索之间的执行器隔离。

### Modified Capabilities

（无）

## Impact

- `agent-service/app/rag/runtime.py`：新增预热入口与关闭时的任务处理。
- `agent-service/app/agents/tools.py`：检索前通过 `asyncio.to_thread` 获取 runtime。
- `agent-service/app/rag/retriever.py`：查询 embedding 的并发信号量。
- `agent-service/app/agents/intent_router.py`、`orchestrator.py`：异步意图识别。
- `agent-service/app/core/config.py`：新增 `RAG_QUERY_CONCURRENCY`、预热开关配置（默认关闭）。
- `agent-service/app/main.py`：按配置创建后台预热任务，关闭时取消。
- 测试：`test_lazy_runtime.py`、`test_lazy_intent_router.py` 及新增并发/预热测试。

注意：改动 `app/core/` 与 `app/rag/` 会触发提交门禁的 40 题检索评测，提交前需要 Postgres、Milvus 与 DashScope 可用。
