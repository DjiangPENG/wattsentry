# Proposal

## Why

检索返回的父块直接序列化给模型，没有上下文预算：命中多、父块长时可能超出模型窗口，且同一父块可能重复出现。需要一层确定性的装配：去重、按融合分排序、按 token 边界截断，并保证每个进入上下文的结果都有来源行。

## What Changes

- 新增 `agent-service/app/rag/assembly.py`：
  - 按 `(doc_id, parent_id)` 去重，同一父块只保留一次；
  - 有融合分（rrf 模式）时按 `rrf_score` 降序，无分数时保持检索顺序；
  - 为每个父块生成来源行，保持现有 `ref-xxx` JSON 结构并在条目中增加 `source` 字段；
  - 用 Qwen tokenizer 计数，内容预算 = `max_tokens - reserve_tokens`；
  - 超出预算时按 token 边界截断正文并加截断标记，来源行保留；连来源行都放不下则跳过该父块。
- `app/rag/retriever.py`：rrf 路径给父块附加 `rrf_score`；新增 `retrieve_assembled(...)`，内部先 `retrieve` 再调用装配；原 `retrieve` 返回结构不变，评测不受影响。
- `agent-service/app/agents/tools.py`：`retrieve_document_chunks` 改调 `retrieve_assembled`，把装配后的 JSON 文本返回模型，把装配结果里的 `sources` 推给前端。
- `app/core/config.py`：`RAGSettings` 增加 `max_tokens=32768`、`reserve_tokens=2048`；环境变量 `RAG_MAX_TOKENS`、`RAG_RESERVE_TOKENS`。
- `agent-service/.env` 与 `.env.example` 增加上述两个键（`.env` 不提交）。
- 不改：融合逻辑、Milvus 索引、检索接口签名、系统提示中的引用格式。

## Capabilities

### New Capabilities

- `retrieval-assembly`: 定义检索结果的去重、排序、来源行、token 预算与按 token 边界截断行为。

### Modified Capabilities

无。`retrieval-fusion` 的融合与排序规则不变。

## Impact

- 修改：`app/rag/retriever.py`、`app/agents/tools.py`、`app/core/config.py`、`agent-service/.env`、`agent-service/.env.example`；新增：`app/rag/assembly.py`、`tests/test_rag_assembly.py`。
- 依赖：使用已有的 `transformers` 与 `Qwen/Qwen3-Embedding-0.6B` tokenizer，不新增依赖。
- 不影响：Milvus 集合/索引、评测脚本的 `retrieve` 路径、前端 SSE 事件名。
- 模型侧仍是 `ref-xxx` JSON；新增 `source`/`truncated` 字段，引用标记规则不变。

## 验收口径

1. 每题装配文本的 tokenizer 计数 ≤ 32768（含所有来源行与 JSON 结构）。
2. 同一父块在装配结果中只出现一次。
3. 每个进入上下文的结果都有来源行；被截断的父块仍保留来源行并标记截断。
