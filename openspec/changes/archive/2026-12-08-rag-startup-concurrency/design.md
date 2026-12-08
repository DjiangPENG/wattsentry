# Design

## Context

`get_rag()` 目前是纯懒加载单例，首个检索在事件循环线程里同步构建 embeddings 与 Milvus 客户端。现有 `test_lifespan_does_not_build_rag` 与 `test_import_app_main_without_milvus` 是 ac848ee 有意建立的启动契约：没有 Milvus 或模型缓存时，应用仍能 import 和启动。并发检索时，`HuggingFaceEmbeddings.aembed_query` 走 asyncio 默认执行器，意图识别的同步 `route_model.invoke` 也走同一个执行器。`langchain_milvus.Milvus.__init__` 已对多线程构建做了容错：异步客户端创建失败会延迟到 `aclient` 首次访问时在当前事件循环创建。

## Goals / Non-Goals

**Goals:**

- 模型加载不再阻塞事件循环，也不阻塞应用启动。
- 查询侧 embedding 有明确并发上限，避免 CPU 线程超订。
- 意图识别不再与检索争抢默认同步执行器。
- 预热失败时服务保持可用，首次检索可以重试。

**Non-Goals:**

- 不改动离线入库脚本的批处理与 embedding 批次大小。
- 不限制 Milvus 服务端查询并发，也不做多实例共享的信号量。
- 不改变检索结果、排序或引用行为。

## Decisions

### 1. 预热默认关闭，开启时走后台任务 + `to_thread`

新增 `warmup_rag()`：在 `asyncio.to_thread(get_rag)` 中构建 runtime，捕获异常并记录日志，返回是否成功。只有 `RAG_WARMUP_ON_STARTUP=true` 时，lifespan 才通过 `asyncio.create_task` 启动它并保存到 `app.state.rag_warmup`；默认配置下 lifespan 完全不触碰 RAG。

- 默认关闭：保留 ac848ee 建立的启动契约，`test_lifespan_does_not_build_rag` 可以原样通过；Milvus 或模型缓存不可用时服务照常启动。
- 显式开启：给希望降低首个检索延迟的部署使用；后台任务不阻塞启动，失败只记录日志。
- `to_thread` 与预热开关无关：首次检索的构建始终在工作线程完成，事件循环不会被 `threading.Lock` 卡住。
- `Milvus` 在子线程构建是安全的：`langchain_milvus` 构造时会容忍 `AsyncMilvusClient` 创建失败，并在事件循环内首次访问 `aclient` 时补建。

替代方案：默认开启预热。会改写现有生命周期测试，并让启动行为依赖外部模型缓存，放弃。

### 2. 配置开关与并发上限

`RAGSettings` 新增：

- `RAG_WARMUP_ON_STARTUP`（bool，默认 false）
- `RAG_QUERY_CONCURRENCY`（int，默认 2）

并发数在 `ParentChunkRetriever` 构造时归一化为 `max(1, value)`，避免 0 或负数把检索永久堵死。选择默认 2：16 核 CPU 上单个 0.6B 模型推理已经会利用多线程，2 路并行能提高吞吐又不会让 OMP 线程严重超订；需要更高吞吐时再调。

### 3. 信号量包住 embedding 调用点

- `_retrieve_function` 路径：`asimilarity_search_with_score` 内部完成 embedding，因此信号量包住整个调用。
- `_retrieve_rrf` 路径：信号量只包住 `recall_dense` 中的 `aembed_query`，Milvus 搜索和 rerank 不占额度。
- 多概念检索的每个子查询都会经过上述路径，因此天然共享同一信号量。

信号量使用 `asyncio.Semaphore`，在 `ParentChunkRetriever.__init__` 创建。Python 3.10+ 的 Semaphore 构造不绑定事件循环，首次 `acquire` 时才绑定；生产环境只有一个事件循环，测试每个用例新建 retriever。

替代方案：包装 embedding 对象并覆写 `aembed_query`。同步 `embed_query` 无法等待异步信号量，且需要同时覆盖多个调用点，放弃。

### 4. 意图识别异步化

`IntentRouter` 新增 `aroute()`，规则匹配保持同步，模型调用改用 `route_model.ainvoke`。`route_node` 改为 `async def` 并 `await get_router().aroute(...)`。保留同步 `route()` 供脚本与现有调用使用。

替代方案：给意图识别单独开线程池。需要额外的池生命周期管理，且 `ainvoke` 已经是非阻塞 HTTP，直接异步更简单。

### 5. 关闭流程

只有开启预热时才会存在预热任务：lifespan 关闭时先取消未完成的任务，短暂等待取消传播，再调用 `close_rag()`。默认关闭时直接调用 `close_rag()`（未初始化则是 no-op）。`to_thread` 无法中止底层模型加载线程，因此开启预热时关闭最多等待一次模型加载完成；`close_rag()` 会获取同一把构建锁，保证不会在构建中途释放资源。这个等待有界，不会无限挂起。

## Risks / Trade-offs

- [后台构建线程在关闭后完成并写回 `_runtime`] → `close_rag()` 获取构建锁并在构建完成后关闭资源；进程退出前线程不会访问已关闭的 Milvus 客户端。
- [信号量跨事件循环复用] → 生产只有一个事件循环；测试不得跨 `asyncio.run` 复用同一个 retriever。
- [并发 2 限制了多概念检索的并行度] → 这正是保护 CPU 的目标；可通过配置调大。
- [默认关闭意味着首个检索仍要等待模型加载] → 这是保留现有启动语义的代价；需要降低首请求延迟时显式开启 `RAG_WARMUP_ON_STARTUP`。
- [预热失败只在日志中可见] → 首次检索仍会重试；`/ready` 保持现有的 Postgres/Milvus 检查，不把模型缓存纳入就绪条件。
- [改 `app/core/` 与 `app/rag/` 触发提交评测] → 提交前必须启动 Postgres、Milvus 并确认 DashScope 可用。

## Migration Plan

无数据迁移。新增配置项有默认值，预热默认关闭，现有 `.env` 不需要修改，启动行为与当前一致。需要降低首个检索延迟或调整并发时再显式设置。回滚只需恢复旧代码，配置项会被忽略。

## Open Questions

（无）
