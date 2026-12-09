# Proposal

## Why

助手回答已经带 `[ref-xxx]` 标记，后端也产出了来源内容，但前端既没有渲染引用，也没有来源面板；多个工具检索的结果还会互相覆盖，用户无法核验答案依据。同时，用户看不到助手为什么选择某个工作流、调用了哪些工具，排障和信任成本高。

## What Changes

- 助手回答新增可折叠的「思考过程」：展示意图路由结果与理由，以及每次工具调用的名称、参数、返回摘要和状态。
- 修复多轮检索的来源冲突：每次检索返回全局唯一的引用标识，服务端合并并在一条回答内统一编号。
- 引用 `[ref-xxx]` 在前端渲染为可点击的 `[n]`，点击打开右侧来源抽屉，显示来源编号、章节路径、文档名、文档 id、原文内容和「打开文档」入口。
- 思考过程与来源按 AI 消息持久化，刷新或重新进入会话后仍然可见。
- 新增 `GET /api/v1/documents/{doc_id}/file`，用于打开被引用文档的原始文件。
- 调整系统提示词，要求引用必须逐字使用检索结果返回的引用标识。

## Capabilities

### New Capabilities

- `chat-transparency`: 对话中思考过程与引用来源的生成、流式推送、持久化和交互展示行为。

### Modified Capabilities

- `storage-ops-advisor`: 引用标注要求从「对应本次检索」收紧为「对应合并后的来源，且同一回答内跨多次检索的引用标识全局唯一」。

## Impact

- 后端：`app/agents/orchestrator.py`（意图事件）、`app/agents/tools.py`（唯一引用标识）、`app/agents/schemas.py`（trace 状态）、`app/modules/chat/service.py`（工具事件、来源合并、持久化）、`app/modules/chat_thread/service.py` 与 `schemas.py`（历史返回 trace）、`app/modules/document/router.py`（原文下载）。
- 前端：`AdvisorPage.tsx`、`api.ts`、`types.ts`、`MarkdownMessage.tsx`、`styles.css`；新增 TraceBlock 和 SourceDrawer。
- 依赖：使用 LangGraph 内置 `tools` 流模式与 `ToolCallTransformer`，不新增第三方依赖。
- 不做：文档图片解析与展示（由 `document-images` 单独处理）。
