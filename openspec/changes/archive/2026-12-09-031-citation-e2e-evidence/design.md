# Design

## Context

动机见 `proposal.md`。与实现相关的现状：

- `frontend/playwright.config.ts` 使用 `testDir: './e2e'`、`baseURL: http://127.0.0.1:4173`，`webServer` 执行 `npm run build && npm run preview`。
- 现有 E2E 用 `page.route` mock 接口：先注册 `**/api/v1/**` 的 404 兜底，再注册具体路由；Playwright 后注册的路由优先。
- 顾问页从 `GET /api/v1/chat-threads/{id}/messages` 读取历史，`ChatMessage` 支持 `trace` 与 `additional_info`。
- `MarkdownMessage` 把能映射到来源的 `[ref-xxx]` 渲染为 `.source-citation` 按钮；`SourceDrawer` 用 `.source-drawer__ref`、`.source-drawer__meta`、`.source-drawer__content`、`.source-drawer__close`、`.source-drawer__open` 展示来源。
- `document-reader.spec.ts:206` 已经点击过引用按钮，但只断言「打开文档」链接，没有覆盖面板内容、切换、关闭与思考过程。
- 本变更不改产品代码。

## Goals / Non-Goals

**Goals:**

- 新增一条确定性 Playwright 用例，覆盖思考过程、引用按钮、来源面板打开/切换/关闭与「打开文档」链接。
- 新增一条未知引用标识的降级用例，确认不可点击且保持纯文本。
- 产出 `reports/e2e/citation.png`，作为引用面板与思考过程同屏的证据。

**Non-Goals:**

- 不测试真实 SSE 流式检索或真实模型输出。
- 不修改前后端实现、接口或依赖。
- 不并入 6.3 保存中断与 6.4 错误分支的回归；它们已有 `interrupt.spec.ts` 与 `error.spec.ts`。

## Decisions

1. **直接 mock 历史消息，不触发 `POST /api/v1/chat`**：在 `chat-threads/*/messages` 返回一条带 `trace` 和两个 `additional_info` 来源的助手消息，页面加载后即可断言，避免流式时序不稳定。
2. **用两条来源验证切换与编号**：回答内容包含 `[ref-001]` 与 `[ref-002]`，来源分别编号 1、2；点击 `[2]` 后面板切换到第二条来源，编号与文档 ID 同时变化。
3. **断言稳定类名加可见文本**：除了 `.source-drawer` 等结构类名，还断言 `ref-001`、文档名、章节路径、`文档 #108` 和原文片段，降低纯类名断言的脆弱性。
4. **截图放在面板打开且内容可见之后**：复用 `error.spec.ts` 的 `screenshotPath()`（相对 `frontend/` 解析到 `../reports/e2e`），文件名 `citation.png`。
5. **未知引用单独成例**：`[ref-999]` 不在 `additional_info` 中，断言 `.source-citation` 数量不变且文本保留，覆盖「无来源的引用标记」场景。
6. **保留 `auth/csrf` mock**：与现有 spec 的路由顺序一致，即使只读加载当前不依赖它，也避免后续页面初始化变化时出现意外 404。

## Risks / Trade-offs

- [类名重构导致用例失效] → 同时断言用户可见文本，失败时能区分是结构变化还是行为回归。
- [截图包含异步渲染中的空面板] → 先等待 `.source-drawer__content` 可见再截图。
- [4173 端口被占用] → `--strictPort` 会快速失败；运行前确认端口空闲。
