# Tasks

## 1. 后端建议生成

- [x] 1.1 在 `agent-service/app/modules/chat/schemas.py` 增加 `SuggestionRequest`（`thread_id: UUID`）与 `SuggestionResponse`（`suggestion: str | None`），运行 `python -c "from app.modules.chat.schemas import SuggestionRequest, SuggestionResponse"` 确认可导入
- [x] 1.2 新增上下文提取逻辑：从 checkpointer 快照取最近 6 条 `HumanMessage`/`AIMessage` 文本，跳过 `ToolMessage` 和带 `tool_calls` 的 AI 消息，每条截断 300 字；不足一组问答时返回空，用单测验证筛选与截断结果
- [x] 1.3 实现建议生成器：复用 `settings.llm` 初始化模型、关闭 thinking、`max_tokens` 约 64，提示词要求输出一句 15–40 字中文追问；输出去除引号/换行/Markdown 并截断 50 字，用单测验证清洗（空输出、超长、带引号、多行）
- [x] 1.4 新增 `POST /api/v1/chat/suggestion` 路由：校验登录与 CSRF、按 `find_owned` 校验归属（非本人返回 404），模型调用包 8 秒超时，任何异常/超时返回 200 + `suggestion: null`；用单测覆盖成功、空上下文、模型异常、非本人会话
- [x] 1.5 推荐建议请求不写数据库、不写 checkpointer；用 fake repository/agent 的单测断言调用过程中没有写入操作，并运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q tests/test_chat_suggestion.py` 全部通过
- [x] 1.6 在 `agent-service/app/core/config.py` 的 `LLMSettings` 增加 `suggestion_enabled`（alias `CHAT_SUGGESTION_ENABLED`，默认 `True`），建议路由在关闭时直接返回 `suggestion: null`；单测覆盖关闭时不查快照、不调用模型

## 2. 前端请求与生命周期

- [x] 2.1 在 `frontend/src/api.ts` 新增 `requestSuggestion(threadId, signal)`，POST `/chat/suggestion` 并返回 `string | null`；在 `frontend/src/types.ts` 补充响应类型，运行 `cd frontend && npm run build` 确认类型通过
- [x] 2.2 在 `AdvisorPage.tsx` 增加建议状态、`AbortController` 与递增请求序号：仅在回复正常结束（收到 `done`、无中断、无错误）且输入为空时触发一次；运行 `npm run lint` 确认无 Hook 依赖告警
- [x] 2.3 实现清除规则：开始输入、发送消息、`openThread`/`newThread`、收到中断、收到错误、组件卸载时清空建议并 abort 未完成请求；用 Playwright mock 验证切换会话后旧建议不出现
- [x] 2.4 在 `AdvisorPage.tsx` 读取并写入 `localStorage` 的 `wattsentry_suggestion_enabled`（缺省视为开启），关闭时跳过建议请求与渲染；用 e2e 验证关闭后回复结束不出现建议、刷新后保持关闭

## 3. 输入框 ghost text 与采纳

- [x] 3.1 在 `.chat-composer` 内渲染绝对定位的灰色 ghost text 层，与 TextArea 内边距/字号对齐、`pointer-events: none`、仅输入为空且有建议时显示；在 390px 与 1440px 视口截图确认不遮挡发送按钮、不与 placeholder 重叠
- [x] 3.2 在 TextArea 的 `onKeyDown` 实现 Tab / ArrowRight 采纳（校验输入为空、非 IME 组合输入、`preventDefault`），采纳后填入输入框且不自动发送；有建议时 `.composer-hint` 显示"Tab 采纳建议"；用 Playwright 验证 Tab 采纳后 Enter 发送
- [x] 3.3 新增 `frontend/e2e/prompt-suggestion.spec.ts`，用 `page.route` mock `/api/v1/chat/suggestion` 与聊天流，覆盖：正常回复后显示建议、输入字符后消失、Tab 采纳后发送、中断时不显示；运行 `cd frontend && npm run e2e` 通过
- [x] 3.4 在 `.composer-hint` 增加「建议 开/关」切换控件，点击立即清除或恢复建议，390px 视口不溢出；用 Playwright 覆盖关闭后不再请求、重新开启后恢复

## 4. 集成验证

- [x] 4.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`，确认全量测试通过且新增用例不触发网络
- [x] 4.2 运行 `cd frontend && npm run build && npm run lint`，确认构建与静态检查通过
- [x] 4.3 启动后端与前端手工走查：完成一轮问答 → 建议出现 → Tab 采纳 → Enter 发送；关闭开关后不再出现建议、重新开启后恢复；`CHAT_SUGGESTION_ENABLED=false` 时接口返回 null；模型不可用时建议静默消失且聊天不受影响；确认会话历史中没有建议消息

## Workflow follow-up

- 所有任务完成后归档本 change（`/opsx:archive`），归档前运行 `openspec validate chat-prompt-suggestions --strict`。
