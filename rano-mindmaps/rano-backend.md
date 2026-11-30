# Rano 后端技术架构（agent-service）

## 技术栈

- 语言与运行时
  - Python >=3.14
  - uv 依赖管理 + uv.lock
- Web 框架
  - FastAPI
  - Uvicorn
  - fastapi.sse EventSourceResponse
- 配置与校验
  - Pydantic v2
  - pydantic-settings 读取 .env
- 数据访问
  - SQLAlchemy 2.0 async
  - asyncpg 业务库驱动
  - psycopg3 连接池（checkpoint）
- 智能体
  - LangChain 1.4
  - LangGraph 1.2
  - langgraph-checkpoint-postgres
  - langchain-mcp-adapters（已声明）
- 对话模型
  - DeepSeek
  - extra_body thinking=disabled
- 向量模型
  - Qwen3-Embedding-0.6B
  - 本地 CUDA
  - normalize_embeddings
- 向量库
  - Milvus 3.0
  - dense + sparse 双向量
  - BM25 中文分词
- 重排模型
  - 阿里 gte-rerank-v2
- 文档解析
  - MinerU（PDF / DOCX → Markdown）
- 日志
  - structlog
  - 彩色控制台
  - SQLAlchemy 降噪

## 启动与生命周期

- main.py
  - 脚本模式 sys.path 处理
  - configure_logging(LOGGING_LEVEL)
  - 注册路由 documents / chat-threads / chat
  - 挂载全局异常处理器
- lifespan 启动
  - check_database() 探活
  - init_checkpointer() 自动建表
  - init_rano_orchestrator() → app.state.agent
- lifespan 关闭
  - close_checkpointer()
  - close_database()
  - close_rag()

## API 层

- GET /health 健康检查
- documents
  - GET /api/v1/documents?doc_type=
  - GET /api/v1/documents/candidates
  - Query 参数：doc_types / version_min / limit_per_type
- chat-threads
  - POST 新建会话
  - GET 当前用户会话列表
  - PATCH /{id} 重命名
  - DELETE /{id} 删 checkpoint + 元数据
  - GET /{id}/messages 读取历史
- chat
  - POST /api/v1/chat 返回 SSE
  - x-user-id 请求头标识用户
  - 流开始前校验会话归属
- 异常处理
  - ApplicationError → status_code / code / message
  - ChatThreadNotFoundError → 400

## 分层架构（模块化单体）

- Router：参数解析 / 依赖注入 / 状态码
- Service：业务编排 / 事务 / Agent 调用
- Repository：纯数据库读写
- Models：SQLAlchemy ORM
- Schemas：Pydantic 请求响应模型
- common：Base + CreateAtMixin / UpdateAtMixin

## 对话链路

- ensure_thread_owned 校验归属
- _drop_orphan_tool_calls 清理断连残缺工具调用
- agent.astream_events(version=v3, CustomTransformer)
- aiostream.merge 双路合并
  - messages：文本增量
  - custom：工具推送的 additional_info
- SSE 事件
  - message：逐段文本
  - additional_info：引用来源
  - error：流内异常兜底
  - done：[DONE] 结束标识
- 异常兜底：响应头已发出时只能发 error 事件

## Agent 设计

- 已启用：rano_advisor.create_agent
  - 系统提示词
    - 信息不足先追问用户画像
    - 推荐必须先查候选文档
    - 条目问题必须先检索
    - 禁止编造文档外内容
    - 事实陈述带 [ref-xxx] 引用
    - 回答简短精确
  - RanoAgentContext(user_id) frozen
  - Postgres checkpointer 持久化会话
- 工具集
  - query_candidate_documents
    - 按 doc_type 查询
    - version_min 版本过滤
    - limit_per_type 限量
  - retrieve_document_chunks
    - asyncio.wait_for 超时控制
    - 结果编号 ref-001...
    - get_stream_writer 推送 additional_info
    - 返回 JSON 供模型引用
  - save_rano_plan
    - 用户身份取自 runtime.context
    - 主表 + 方案项同事务
    - 失败整体回滚
- 未启用：orchestrator.py
  - route 意图识别节点
  - chitchat 闲聊
  - recommendation_plan 运维推荐（占位）
  - ticket 工单（占位）
  - human_handoff 转人工（占位）
  - fallback 兜底

## RAG

- 入库
  - scripts/ingest_rag.py 批量摄入
  - 数据源 data/raw/kb
  - 解析
    - .md 直接读取
    - PDF / DOCX → MinerU
    - LLM 修复 Markdown 标题层级
  - 父块
    - MarkdownHeaderTextSplitter
    - # / ## / ### / #### 章节层级
    - section_path 数组列
    - 写入 PostgreSQL parent_chunks
  - 子块
    - RecursiveCharacterTextSplitter 500/50
    - 拼接章节路径前缀补充语义
    - 写入 Milvus child chunks
  - 按 doc_id 先删后写，可幂等重建
- 检索
  - dense + sparse 混合召回
  - fetch_k=25 多召回
  - gte-rerank-v2 重排后取 k
  - doc_id 限定单文档检索
  - child → parent_id → 回查父块
  - 按召回顺序拼装，引用顺序稳定
- 运行时单例
  - embeddings
  - vector_store
  - rag_pipeline
  - retriever
- 检索超时可配置 RAG_RETRIEVE_TIMEOUT

## 数据存储

- PostgreSQL 业务表
  - documents 文档元数据
  - chat_threads 会话元数据
  - parent_chunks 父知识块
  - rano_plans 方案主表
  - rano_plan_items 方案项
- PostgreSQL LangGraph checkpoint 表
- Milvus rano_docs collection
- MinIO 对象存储（Milvus 依赖）

## 基础设施

- database.py：异步引擎池 pool_pre_ping / recycle
- get_session 依赖注入
- checkpointer.py：psycopg AsyncConnectionPool 1~5
- config.py：app / db / llm / rag / logging 分组
- logging.py：structlog + contextvars

## 部署

- docker-compose
  - postgres:16
  - etcd v3.5.13
  - minio
  - milvus v3.0.0
  - attu 控制台
- rano-net 桥接网络
- 前端 nginx 反代 /api
- 后端暂无 Dockerfile（uv 本地运行）

## 现状风险与待办

- additional_info 事件前端未消费
- 前端引用的 documents/download 后端不存在
- orchestrator.py 意图路由未接线
- 身份仅 x-user-id，JWT / argon2 已声明未启用
- 无测试目录
- requires-python >=3.14 与运行环境需对齐


