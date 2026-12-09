# Tasks

## 1. 后端思考过程事件

- [x] 1.1 在 `app/agents/orchestrator.py` 的 `route_node` 中通过 `get_stream_writer()` 发送意图 trace（工作流名称、`RouteResult.reason`、完成状态），闲聊与兜底分支也要发送；验证：用一次真实对话的 SSE 输出确认收到 `event: trace` 且包含意图与理由
- [x] 1.2 在 `app/modules/chat/service.py` 注册 `ToolCallTransformer` 并处理 `method == "tools"` 的 `tool-started`、`tool-finished`、`tool-error`，转换为 `TraceStep`（用户可读步骤名称、状态、耗时、结果摘要、工具标识、调用参数、返回内容），返回内容按 12000 字符上限截断并标记；验证：检索类工具调用能收到 running 与 done 两条 trace，参数与工具入参一致
- [x] 1.3 实现工具结果摘要：检索工具输出「检索到 N 段原文（文档 …）」、候选查询输出「找到 N 份候选文档」、保存方案输出成功/失败信息；文档 ID 超过 6 个时截断；无法识别的输出使用通用摘要；验证：三类工具各触发一次，trace 摘要与返回内容一致
- [x] 1.4 为 `AgentState` 增加 `trace_info` 合并 reducer，在流结束后把本轮 trace 写入最终 AI 消息 id；验证：连续两轮对话后两条 AI 消息各自有独立 trace，互不覆盖

## 2. 后端引用来源

- [x] 2.1 修改 `app/agents/tools.py` 的 `retrieve_document_chunks`，每次调用生成唯一引用标识（如 `ref-<token>-001`）；同步修改 `app/agents/advisor.py` 的提示词，要求逐字引用检索结果中的标识；验证：单次回答中连续两次检索返回的标识集合无交集
- [x] 2.2 修改 `ChatService` 的来源处理：合并多次 `additional_info` 而非覆盖，按到达顺序分配展示编号，并把合并结果随最终 AI 消息写入状态；验证：两次检索后来源数量为两次之和，编号连续且引用可定位
- [x] 2.3 扩展 `ChatMessageResponse` 与历史接口，按 AI 消息返回 `trace` 和合并后的 `additional_info`；验证：调用 `GET /api/v1/chat-threads/{id}/messages` 能看到两条字段，旧消息返回空值
- [x] 2.4 新增 `GET /api/v1/documents/{doc_id}/file`，按 `doc_id` 查找文件并内联返回；验证：存在的文档返回 200 且可预览，未知 ID 返回 404，构造 `../` 路径不能读到知识库目录外文件

## 3. 前端 SSE 与类型

- [x] 3.1 在 `frontend/src/types.ts` 增加 `TraceStep`、`SourceItem`，并扩展 `ChatMessage` 的 `trace` 与 `additional_info` 字段；验证：`npm run build` 通过
- [x] 3.2 在 `frontend/src/api.ts` 的 `streamChat` 增加 `onTrace`、`onSources` 回调，`handleSseEvent` 识别 `trace` 与 `additional_info` 并解析为对象；验证：一次包含工具调用的对话能触发两种回调，未知事件仍被忽略

## 4. 前端思考过程

- [x] 4.1 在 `AdvisorPage.tsx` 中扩展助手消息状态，按 `tool_call_id` 更新 trace 步骤（running → done/error），连续同类工具合并为分组，流式期间自动展开；验证：工具调用过程中先出现 running，再变为已完成
- [x] 4.2 新增可折叠的思考过程区块：默认渲染意图分类与可读理由、按工具类型分组的名称/次数/耗时/状态和摘要；点击单步后展开调用参数、工具标识和返回内容预览，支持「展开全部」与超长提示；验证：一轮包含两次检索的回答显示四个步骤，点击可折叠/展开
- [x] 4.3 历史消息加载时把 `trace` 注入对应助手消息；旧消息无 trace 时不显示空区块；验证：刷新页面后步骤仍在，旧会话不出现空容器

## 5. 前端引用与来源面板

- [x] 5.1 将来源集合转换为 `MarkdownMessage` 的 `sourceRefs` 并传入 `onSourceClick`，让 `[ref-xxx]` 渲染为可点击编号；验证：回答中的引用显示为 `[1]` 等按钮，未知引用保持纯文本
- [x] 5.2 新增来源面板组件：展示引用标识、章节路径、文档名、文档 ID、来源原文和「打开文档」链接，支持切换与关闭；验证：点击不同引用时面板内容切换，关闭后聊天滚动位置不变
- [x] 5.3 在 `styles.css` 增加思考过程、来源面板与引用按钮样式，宽屏并排、窄屏覆盖；验证：`npm run build` 通过，在 1280px 与 768px 两种宽度下布局不溢出
- [x] 5.4 「打开文档」链接到 `/api/v1/documents/{doc_id}/file` 并在新标签页打开；验证：点击后浏览器直接预览 PDF，非 PDF 文件按附件行为返回

## 6. 集成验证

- [x] 6.1 真实对话验证多轮检索：一轮中触发至少两次 `retrieve_document_chunks`，确认思考过程完整、来源无覆盖、每个引用都能打开正确原文；验证：逐条点击引用核对内容
- [x] 6.2 验证持久化与兼容：刷新页面后 trace 与引用仍在；打开本能力上线前的旧会话不报错；验证：新旧会话各抽查一次
- [ ] 6.3 回归方案确认流程：`save_ops_plan` 触发 interrupt 时思考过程显示保存步骤，确认/取消后对话继续，历史记录与引用不丢；验证：完整走一次保存与取消
- [ ] 6.4 回归错误分支：检索超时、工具报错、未登录或会话失效时页面提示正常；验证：`npm run build` 通过并抽查上述错误路径

## Workflow follow-up

- 实现完成后运行 `openspec validate chat-trace-and-citations --strict` 并归档该 change。
