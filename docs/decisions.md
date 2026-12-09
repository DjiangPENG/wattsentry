# 收尾决策记录

> 记录三个关键选型的依据、代价与回滚路径。依据来自仓库代码与运行约束；涉及配置时只写变量名，不记录实际值。

| # | 决策 | 一句话结论 | 回滚/替代成本 |
| --- | --- | --- | --- |
| 1 | FastAPI + LangGraph | FastAPI 承担 HTTP/SSE 与鉴权，LangGraph 承担可中断的对话编排 | 保留 FastAPI 容易；替换 LangGraph 要重写中断与恢复，成本高 |
| 2 | PostgreSQL + Milvus | Postgres 存事务数据和检查点，Milvus 存稠密/稀疏向量做混合检索 | 恢复数据卷成本低；迁到单库向量方案成本高 |
| 3 | 本地 Embedding 走 CPU | 4GB 显存下优先保证可用性，接受较慢的向量计算 | 换设备只需改配置；换模型需要重新入库 |

## 1. 为什么选 FastAPI + LangGraph

### 选择

后端用 FastAPI 提供 HTTP、SSE、鉴权和 OpenAPI 文档；对话流程用 LangGraph 的 `StateGraph` 编排，并用 PostgreSQL checkpointer 保存中断与恢复状态。

### 依据

- `agent-service/app/main.py` 创建 FastAPI 应用，lifespan 中初始化 checkpointer 与 orchestrator，并注册 auth、document、chat_thread、chat、profile 路由；`/docs` 直接来自 FastAPI 的 OpenAPI。
- `agent-service/app/agents/orchestrator.py` 用 `StateGraph` 注册 route、clarify、chitchat、recommendation_plan、ticket、human_handoff、fallback 等节点，编译时注入 `AsyncPostgresSaver`。
- 对话需要 SSE 流式输出、中断确认和刷新后恢复；LangGraph 的检查点与 interrupt 语义直接支撑这些行为，自己实现会重复造状态机与持久化。
- FastAPI 的异步模型与 SQLAlchemy async、httpx、SSE 流式响应一致，避免了同步框架下的线程池绕行。

### 代价与风险

- 两层框架叠加：FastAPI 管请求生命周期，LangGraph 管对话状态，排障需要同时理解路由、图节点和 checkpointer。
- LangGraph 的部分流式 API 仍标注 beta，升级可能改变事件顺序或中断语义；需要靠测试和版本固定兜底。
- 状态 schema 与图边一旦变化，历史检查点可能不兼容；需要迁移或清理策略。

### 回滚或替代

- 低成本：保留 FastAPI，固定 LangGraph 版本，不在不了解影响时升级；出问题时回退到上一个镜像标签。
- 高成本：保留 FastAPI，把 LangGraph 换成显式 async 状态机或函数管线；需要重新实现中断、恢复、trace 和检查点持久化，等于重写编排层。
- 不选 Django/Flask 的原因：Django 对当前异步流式与轻量 API 偏重，Flask 原生异步与类型/OpenAPI 支持不如 FastAPI 直接。

## 2. 为什么 PostgreSQL + Milvus 双存储

### 选择

PostgreSQL 保存用户、会话、文档元数据、处置方案和 LangGraph 检查点；Milvus 保存文档切片的稠密向量与 BM25 稀疏向量，负责召回。

### 依据

- PostgreSQL 表覆盖 `users`、`auth_email_tokens`、`chat_threads`、`documents`、`ops_plans`、`ops_plan_items`，这些数据需要事务、关联查询和稳定更新。
- `agent-service/app/rag/runtime.py` 使用 Milvus 的 `BM25BuiltInFunction`，并同时启用 `dense` 与 `sparse` 两个向量字段。
- `agent-service/app/rag/retriever.py` 分别执行稠密与稀疏召回，再做 RRF 融合；稀疏路使用 BM25 度量。
- LangGraph 的 `AsyncPostgresSaver` 直接复用 PostgreSQL，不额外引入检查点存储。
- 业务数据与向量数据的访问模式不同：前者要事务与条件查询，后者要 ANN 检索与混合排序；拆开后各自用合适的索引。

### 代价与风险

- 两套存储带来两套备份、监控、凭据和故障处理；部署上还要维护 Milvus 依赖的 etcd 与 MinIO。
- 没有跨存储事务：文档元数据写入与向量入库可能短暂不一致，入库失败需要补偿或重跑。
- 检索链路依赖 Milvus；Milvus 不可用时问答的检索能力不可用，当前没有单库兜底。
- 双存储增加了部署体积和排障面，小规模场景本来可以用单库向量方案换简单。

### 回滚或替代

- 低成本：Milvus 异常时优先恢复其数据卷（etcd、MinIO、Milvus）而不是重建集合；只影响排序时可关闭稀疏召回（`RAG_RRF_SPARSE_ENABLED`）退化为稠密单路。
- 中成本：保留 PostgreSQL，把检索降级为关键词/元数据过滤；会牺牲语义召回质量。
- 高成本：迁移到 PostgreSQL + pgvector 单库方案；需要新增向量表、重写检索与融合、重新计算全部向量并重新入库，适合规模较小且更看重运维简单的场景。
- 任何重建集合或重新入库都属于敏感操作，必须先备份并获得明确确认。

## 3. 为什么本地 Embedding 固定走 CPU

### 选择

使用本地 Embedding 模型生成向量；在当前 4GB 显存的机器上通过 `RAG_EMBEDDING_DEVICE` 选择 CPU 执行，不把模型计算放到 GPU。

### 依据

- `README.md` 记录本机 RTX 3050 只有 4GB 显存，加载 Qwen3-Embedding 会 OOM；`CLAUDE.md` 也把“不要随意切回 CUDA”列为已知坑。
- `agent-service/app/core/config.py` 用 `RAG_EMBEDDING_MODEL` 和 `RAG_EMBEDDING_DEVICE` 分别控制模型与设备，切换设备不需要改代码。
- 本地模型避免按 token 计费的远程 Embedding 调用，文档内容不出本机；配合 `HF_ENDPOINT`、`HF_HUB_OFFLINE` 等变量使用镜像与离线缓存。
- 检索与入库共用同一模型和维度，保证查询向量与文档向量在同一空间。

### 代价与风险

- CPU 推理明显慢于 GPU，入库批量向量化和在线查询都会增加延迟；并发高时还会与 API 进程争抢 CPU。
- 本地模型需要缓存权重；离线或镜像配置缺失时会出现“找不到模型”，属于环境问题而不是代码回退。
- 0.6B 级模型在效果与资源之间取平衡；换更大模型会提高显存/内存与延迟。

### 回滚或替代

- 低成本：显存足够的机器上把 `RAG_EMBEDDING_DEVICE` 指向 CUDA；同一模型与维度下不需要重新入库。
- 中成本：改用远程 Embedding API；需要改配置与调用代码，并评估网络、费用与文档出域风险；模型或维度变化时需要重新入库。
- 高成本：更换 Embedding 模型；必须重新计算并写入全部向量，涉及集合重建与完整入库，需先备份并明确确认。
- 短期保守方案：继续使用 CPU，接受较慢的入库和查询，优先保证服务可用与结果可复现。
