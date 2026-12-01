# Design

## Context

- [tools.py](../../../agent-service/app/agents/tools.py) 目前把检索到的父块直接 `json.dumps(sources)` 返回模型，没有 token 预算；[retriever.py](../../../agent-service/app/rag/retriever.py) 的 rrf 路径只在父块上附加 `rrf_channels`，融合分 `FusedCandidate.score` 没有带出来。
- 项目已依赖 `transformers`，embedding 模型 `Qwen/Qwen3-Embedding-0.6B` 的 tokenizer 已在本地缓存；不需要新增依赖。
- 动机见 proposal.md。

## Goals / Non-Goals

**Goals:**

- 装配结果可预测：去重、按融合分排序、每条带来源行、总 token 不超预算。
- 截断发生在 token 边界，截断后仍可引用。
- 不改变融合逻辑、评测用的 `retrieve` 返回结构与前端事件名。

**Non-Goals:**

- 不做语义压缩、摘要或二次改写；只做去重、排序、截断。
- 不改系统提示与 `ref-xxx` 引用格式。
- 不改 Milvus 索引或检索参数。

## Decisions

1. **`assembly.py` 提供纯函数 + 可注入 tokenizer。**
   `assemble_chunks(chunks, ref_prefix, token_counter=None, max_tokens=None, reserve_tokens=None) -> AssemblyResult`。默认 tokenizer 用 `AutoTokenizer.from_pretrained(settings.rag.embedding_model)` 懒加载；测试传假计数器，不联网。`AssemblyResult` 包含 `text`、`sources`、`tokens`、`budget`、`truncated_ids`、`included_ids`。

2. **保持 `ref-xxx` JSON。**
   每个条目是 `{"source": "[ref-xxx-001] 文档 …", "doc_id":…, "doc_name":…, "section_path":[…], "content":…, "truncated":bool}`。`text` 是紧凑 JSON（`ensure_ascii=False, separators=(",", ":")`），token 计数直接对最终 `text` 做，包含来源行和 JSON 结构。引用键不变，系统提示无需修改。

3. **去重与排序。**
   先去重（`(doc_id, str(parent.id))`，保留首次出现），再排序：若父块带 `rrf_score` 则按 `(-rrf_score, doc_id, parent_id)` 降序；否则保持检索顺序。retriever 的 rrf 路径把 `candidate.score` 附加为 `parent.rrf_score`。

4. **预算与截断。**
   预算 `budget = max_tokens - reserve_tokens`。逐个追加父块并序列化计数；超预算时对正文做二分查找，取能放下的最长 token 前缀，解码后重新计数，必要时逐 token 回退，直到 ≤ 预算；追加 `…（已截断）` 标记并再次计数。来源行在截断前先占位；若来源行 + 最小条目都放不下，跳过该父块。

5. **调用位置。**
   `ParentChunkRetriever.retrieve_assembled(...)` 先调用原 `retrieve`，再调用 `assemble_chunks`；`retrieve` 本身不变，评测继续走原路径。`tools.retrieve_document_chunks` 改调 `retrieve_assembled`，把 `result.text` 返回模型、`result.sources` 推给前端。

6. **配置。**
   `RAGSettings` 增加 `max_tokens`（别名 `RAG_MAX_TOKENS`，默认 32768）与 `reserve_tokens`（别名 `RAG_RESERVE_TOKENS`，默认 2048）。`.env` 与 `.env.example` 同步加键；`.env` 不提交。

7. **测试替身。**
   `tests/test_rag_assembly.py` 用按空白切分的假 tokenizer，覆盖去重、排序、来源行、预算截断、放不下则跳过、function 顺序；不需要真实模型或数据库。

## Risks / Trade-offs

- [tokenizer 首次加载耗时] → 懒加载单例，只在首次装配时加载；已有本地缓存。
- [decode/encode 漂移导致重新计数略超] → 截断后重新编码计数，逐 token 回退直到不超预算。
- [JSON 结构占用预算] → 按最终 `text` 计数，而不是只算正文，保证真实上下文不超限。
- [按融合分排序会改变 function 模式顺序] → 只有带 `rrf_score` 时才排序，function 模式保持原顺序。

## Migration Plan

- 无索引/数据迁移；新增配置有默认值。
- 回滚：删除 `assembly.py` 与测试，还原 `retriever.py`、`tools.py`、`config.py`、`.env*`。
