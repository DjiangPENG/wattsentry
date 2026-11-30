# Design

## Context

参见 proposal.md 的 Why。当前实现约束：

- `agent-service/app/rag/pipeline.py` 的 `_parse_and_optimize` 只返回 Markdown：`.md` 直接读取，PDF/Word 交给 `mineru` SDK，然后调用一次 LLM 优化标题结构。
- `mineru.ExtractResult` 已经包含 `markdown` 和 `images: list[Image]`，`Image` 有 `name`、`data`、`path`（例如 `images/img_0.png`）。
- 父块和子块只保存文本；`parent_chunks.content` 是引用面板展示的原文。
- 文档原始文件位于 `agent-service/data/raw/kb/`，由 `documents.doc_name` 关联。
- 当前部署是单机 Docker/WSL，没有对象存储；FastAPI 由 nginx 的 `/api/` 反代。

## Goals / Non-Goals

**Goals:**

- 在不改数据库结构的前提下，把 PDF/Word 图片保存为可稳定访问的站内资源。
- 让入库后的父块内容保留图片引用，引用面板无需额外查询即可展示。
- 图片访问有明确的路径与类型安全边界。

**Non-Goals:**

- 不支持 `.md` 文档中的相对路径图片。
- 不做图片 OCR、图注生成、以图搜图或图片审核。
- 不引入对象存储或 CDN。

## Decisions

### 1. 图片存本地按文档隔离目录

**选择**：`agent-service/data/assets/<doc_id>/<image_name>`；重复入库时先删除该目录再写入。

**理由**：当前是单机部署，本地磁盘最简单；按文档隔离便于清理和路径校验；无需新增表。

**备选**：图片存数据库 bytea。会放大 PostgreSQL 与备份体积，读取也慢，不采用。

**备选**：对象存储。需要新增依赖与凭证，当前规模不值得。

### 2. 入库时重写 Markdown 图片链接

**选择**：在切块前把 `![](images/x.png)`、`![](./images/x.png)` 重写为 `/api/v1/documents/<doc_id>/assets/x.png`；其余内容不动。

**理由**：父块内容直接进数据库和来源面板，重写一次后无需前端拼路径；引用面板天然可渲染。

**备选**：入库保留相对路径，前端根据 `doc_id` 拼接。前端需要额外上下文，且历史内容难以兼容，不采用。

### 3. LLM 优化阶段必须保留图片引用

**选择**：在 `MARKDOWN_OPTIMIZATION_PROMPT` 中明确要求逐字保留 Markdown 图片引用；优化完成后比较图片引用数量，若优化结果丢失了图片引用，退回使用未优化的 MinerU Markdown。

**理由**：当前流程会把 MinerU Markdown 交给 LLM 重排标题，LLM 可能顺手删除图片行；图片一旦丢失，后续无法恢复。回退策略保证不丢图，代价是极少数文档标题结构未优化。

**备选**：跳过 LLM 优化。会牺牲现有标题整理质量，不采用。

### 4. 图片访问走文档模块的资源接口

**选择**：`GET /api/v1/documents/{doc_id}/assets/{asset_name}`，校验文档存在、文件名不含路径分隔符、解析后位于 `data/assets/<doc_id>/` 内；只允许 png/jpg/jpeg/gif/bmp/webp，返回 `Cache-Control: no-cache`。

**理由**：与文档列表一样对所有访问者共享，不引入权限模型；集中做路径与类型校验。

**备选**：nginx 直接挂载 assets。需要部署层增加挂载，开发态还要单独配置，不采用。

**安全**：不内联返回 SVG（可能携带脚本）；遇到 SVG 返回 404 或作为附件下载。

### 5. 前端在 Markdown 层支持图片

**选择**：`MarkdownMessage` 增加独立图片块解析，渲染为 `<figure><img loading="lazy"><figcaption>`；仅接受 `http(s)` 或 `/api/` 开头的地址；加载失败时保留替代文本。

**理由**：来源面板和助手回答都复用同一个 Markdown 渲染器；块级解析足够覆盖 MinerU 的图片输出。

**备选**：在来源面板单独写图片组件。会造成两套 Markdown 行为，不采用。

### 6. 重新入库作为显式运维步骤

**选择**：本次只改 ingestion 代码，实际重建通过重新运行 `scripts/ingest_rag.py` 完成；不自动触发。

**理由**：重建会重写父块与 Milvus 子块并消耗 MinerU 额度，必须由运维人员选择时机。

## Risks / Trade-offs

- **LLM 优化丢图** → Prompt 约束 + 图片引用数量校验 + 回退到原始 Markdown。
- **MinerU 对 Word 的图片命名/格式差异** → 先用一份真实 DOCX 验证 `images` 与 Markdown 链接格式；若 SDK 不返回图片，再评估 python-docx 兜底。
- **图片名冲突或非法字符** → 保存前清洗文件名；同名文件加序号；只接受安全扩展名。
- **磁盘增长** → 按文档目录管理，重复入库自动清理；文档下线时手动删除目录。
- **缓存旧图** → 资源接口使用 `no-cache`，避免同名图片更换后浏览器命中旧缓存。
- **SVG 安全问题** → 不内联返回 SVG。
- **旧文档兼容** → 未重新入库的文档没有图片链接，文本引用照常工作。

## Migration Plan

- 无数据库迁移。
- 部署后端代码后，重新运行一次入库脚本；图片目录随文档生成。
- 回滚：停止使用图片渲染即可；删除 `data/assets/` 不影响文本检索。若需回退 chunk 内容，重新入库即可。

## Open Questions

- 无必须在上线前回答的问题。Word 图片格式验证作为实现期风险处理，不改变规格。
