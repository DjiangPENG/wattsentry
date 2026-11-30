# Tasks

## 1. 入库抽取与存储

- [x] 1.1 修改 `app/rag/pipeline.py`，让 PDF/Word 解析返回 Markdown 与 `ExtractResult.images`；把图片写入 `data/assets/<doc_id>/`，写入前清理该文档旧目录，并清洗非法文件名；验证：用一份含图测试文件运行后目录内有图片，重复运行不累积旧文件
- [x] 1.2 在切块前重写 Markdown 图片引用：`images/<name>` 与 `./images/<name>` 改为 `/api/v1/documents/<doc_id>/assets/<name>`，其他链接保持不变；验证：入库后的 `parent_chunks.content` 中图片地址为站内接口路径
- [x] 1.3 更新 `MARKDOWN_OPTIMIZATION_PROMPT` 要求保留图片引用，并在优化后校验图片引用数量；若丢失则回退使用 MinerU 原始 Markdown；验证：构造一个优化结果丢图的用例，确认最终内容仍包含图片

## 2. 图片资源接口

- [x] 2.1 在 `app/modules/document/router.py` 新增 `GET /api/v1/documents/{doc_id}/assets/{asset_name}`，校验文档存在、文件名无路径分隔符、解析路径位于 assets 根目录，按扩展名返回图片与 Content-Type；验证：已有图片返回 200，未知文档/图片返回 404，`..%2F` 路径返回 400 或 404
- [x] 2.2 资源响应设置 `Cache-Control: no-cache`，并拒绝内联返回 SVG；验证：响应头符合预期，SVG 请求不返回可执行内容

## 3. 前端图片渲染

- [x] 3.1 在 `frontend/src/MarkdownMessage.tsx` 增加图片块解析与渲染，保留替代文本、懒加载，并限制地址为 `http(s)` 或 `/api/` 开头；验证：包含图片 Markdown 的回答在页面显示图片，非法地址按文本展示
- [x] 3.2 为图片加载失败增加兜底：隐藏失败图片并展示替代文本，不撑破布局；验证：把图片地址改成不存在的路径后页面不报错
- [x] 3.3 在 `frontend/src/styles.css` 增加图片、图注与最大宽度样式；验证：`npm run build` 通过，窄屏下图片不溢出容器

## 4. 集成验证

- [ ] 4.1 用一份含图 PDF 走完整入库流程（需要 `MINERU_TOKEN`），确认图片写入、Markdown 重写、父块内容可被检索；验证：检索包含该图的章节，来源内容中有可访问的图片地址
- [ ] 4.2 用一份含图 Word 验证 MinerU 的图片返回；若 SDK 不返回图片，记录结论并评估 python-docx 兜底，不静默跳过；验证：Word 入库日志与 assets 目录有明确结果
- [x] 4.3 回归文本文档：无图 `.md` 文档入库、列表、检索和引用面板正常；验证：重新入库一篇现有 `.md` 文档后对比文本内容不变
- [ ] 4.4 前端集成：在引用面板打开含图来源，图片正常显示；未重新入库的旧文档引用不报错；验证：新旧文档各抽查一次并 `npm run build` 通过

## Workflow follow-up

- 实现完成后运行 `openspec validate document-images --strict` 并归档该 change。
- 归档后在运维窗口重新执行入库脚本，验证线上图片可访问。
