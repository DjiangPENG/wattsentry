# Tasks

## 1. 配置项

- [x] 1.1 在 `agent-service/app/core/config.py` 的 `RAGSettings` 增加 `warmup_on_startup`（`RAG_WARMUP_ON_STARTUP`，默认 false）与 `query_concurrency`（`RAG_QUERY_CONCURRENCY`，默认 2），并同步更新 `agent-service/.env.example` 的变量清单；用单测验证默认值（预热关闭）与并发数小于 1 时按 1 归一化

## 2. RAG 预热与非阻塞初始化

- [x] 2.1 在 `agent-service/app/rag/runtime.py` 新增 `async def warmup_rag()`：通过 `asyncio.to_thread(get_rag)` 构建并捕获异常；用单测验证成功返回 true、失败记录后返回 false 且不抛出
- [x] 2.2 在 `agent-service/app/main.py` 的 lifespan 中按配置（默认关闭）创建后台预热任务并保存到 `app.state`，关闭时取消未完成任务；保留 `test_lazy_runtime.py` 的“默认 lifespan 不构建 RAG”测试原样，新增开启预热时的后台任务、不阻塞与关闭取消测试
- [x] 2.3 在 `agent-service/app/agents/tools.py` 的 `retrieve_document_chunks` 中改为 `await asyncio.to_thread(get_rag)` 后再调用检索；用单测验证 runtime 获取发生在工作线程且检索结果不变

## 3. embedding 查询并发上限

- [x] 3.1 在 `agent-service/app/rag/retriever.py` 的 `ParentChunkRetriever` 中创建 `asyncio.Semaphore`，分别包住 `_retrieve_function` 的 `asimilarity_search_with_score` 与 `recall_dense` 的 `aembed_query`；用 fake vector store 统计并发峰值，验证不超过 `RAG_QUERY_CONCURRENCY`
- [x] 3.2 为多概念检索补充测试：三个概念子查询共享同一信号量，峰值仍不超过配置值，且最终结果与未限流时一致

## 4. 意图识别异步化

- [x] 4.1 在 `agent-service/app/agents/intent_router.py` 新增 `async def aroute()`，规则匹配逻辑保持同步，模型调用改用 `ainvoke`；用单测验证寒暄不触发模型调用、异步路径返回结构化结果
- [x] 4.2 把 `agent-service/app/agents/orchestrator.py` 的 `route_node` 改为异步并 `await aroute()`；更新 `test_lazy_intent_router.py` 的 fake router 与节点调用方式，验证意图分支和寒暄分支行为不变

## 5. 集成验证

- [x] 5.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`，确认全量测试通过
- [x] 5.2 默认配置启动后端，确认启动阶段未初始化 RAG；显式开启预热后，在模型加载期间并发请求 `/health` 与 `/ready`，确认健康检查不被阻塞；关闭预热时验证首次检索仍不阻塞事件循环
- [x] 5.3 准备 Postgres、Milvus 与 DashScope 可用后提交：改动 `app/core/` 与 `app/rag/` 会触发 40 题检索评测门禁，确认 hit@5 不低于基线

## Workflow follow-up

- 全部任务完成后运行 `/opsx:archive` 归档本变更。
