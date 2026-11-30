# Proposal

## Why

知识库中的 PDF/Word 文档常含拓扑图、频谱图、接线图和现场照片，但入库流程只保留 Markdown 文本，MinerU 返回的图片被直接丢弃，引用面板只能看到文字，用户无法查看关键图示。

## What Changes

- 入库时保存 MinerU 返回的图片到按文档隔离的资源目录，并把 Markdown 中的图片引用重写为可访问的资源地址。
- 新增文档资源接口，按文档 ID 和图片名返回图片，阻止目录逃逸。
- 前端 Markdown 渲染支持图片块，引用面板中的来源原文可展示内嵌图片；助手回答中若包含图片 Markdown 也能展示。
- 重新入库现有文档，使已入库文档的图片可用。
- 明确不处理 Markdown 文档中的相对路径图片，也不做图片 OCR 或图片检索。

## Capabilities

### New Capabilities

- `document-images`: PDF/Word 入库时的图片抽取、存储、访问与前端展示行为。

### Modified Capabilities

<!-- 无：现有知识库文档分类、元数据与检索需求不变。 -->

## Impact

- 后端：`app/rag/pipeline.py`（抽取与重写图片）、`app/modules/document/router.py`（资源接口）、资源目录 `agent-service/data/assets/`。
- 前端：`frontend/src/MarkdownMessage.tsx`、`frontend/src/styles.css`，以及来源面板对图片的自然渲染。
- 数据：图片存磁盘，不新增数据库表；重新入库会重写 `parent_chunks` 与 Milvus 子块。
- 运维：重新运行 `scripts/ingest_rag.py`，消耗 MinerU 解析额度。
- 不做：Markdown 相对路径图片、图片 OCR、以图搜图、图片审核。
