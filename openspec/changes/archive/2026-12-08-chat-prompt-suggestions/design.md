# Design

## Context

- 聊天页 [AdvisorPage.tsx](../../../../frontend/src/AdvisorPage.tsx) 的输入框是受控的 Ant Design `Input.TextArea`，Enter 发送，Shift+Enter 换行；助手回复通过 `streamChat` 消费 SSE，正常结束时触发 `onDone`。
- 后端 [service.py](../../../../agent-service/app/modules/chat/service.py) 已把会话消息存入 LangGraph checkpointer，`agent.aget_state(config).values["messages"]` 可读取最近消息；会话归属由 `ChatThreadRepository.find_owned` 校验。
- 模型统一经 `init_chat_model(settings.llm.chat_model, ...)` 初始化，并带 `extra_body={"thinking": {"type": "disabled"}}`；`settings.llm` 只暴露 `CHAT_MODEL`、`BASE_URL`、`DEEPSEEK_API_KEY`。
- `UserCenterPage` 目前没有偏好设置区，`profile` 模块也没有偏好字段；数据库初始化脚本只在首次创建数据卷时执行，不宜为 UI 偏好新增迁移。
- 后端测试 `tests/conftest.py` 拦截全部网络连接，新增测试必须 mock 模型；前端 e2e 使用 Playwright 的 `page.route` mock `/api/v1/**`。

## Goals / Non-Goals

**Goals:**

- 每轮正常回复后提供一句与当前会话相关的中文追问建议。
- 建议生成与聊天主链路解耦：失败、超时、慢响应都不影响聊天体验。
- ghost text 只在"可采纳"的状态下出现，键盘采纳后可继续编辑再发送。

**Non-Goals:**

- 不自动发送建议，不做建议点击/采纳率统计。
- 不持久化建议，不跨刷新恢复，不做服务端缓存或推荐模型训练。
- 不替换首屏的静态推荐问题，不修改开始页。
- 不改动聊天流式接口的既有事件与字段。

## Decisions

### 独立端点，不塞进聊天流

新增 `POST /api/v1/chat/suggestion`，请求 `{"thread_id": UUID}`，响应 `{"suggestion": string | null}`。路由挂在现有 chat router 下，复用登录与 CSRF 依赖。

- 备选：在 `done` 事件里附带建议——需要在流结束前完成模型调用，拖慢主回复；模型失败还会污染聊天流。
- 备选：前端本地规则生成——无需调用模型，但无法利用对话语义，只能给出模板化问题。

### 从 checkpointer 提取上下文，不信任前端

服务端按 `thread_id` 读取快照，只取最近的 `HumanMessage` / `AIMessage` 文本（跳过 `ToolMessage`、带 `tool_calls` 的 AI 消息），最多 6 条、每条截断 300 字、总预算约 1500 字；不足一组用户提问 + 助手回答时直接返回 null。

- 备选：前端随请求上传最近消息——请求体膨胀、可被伪造，且与持久化历史可能不一致。
- 备选：维护单独的会话摘要表——增加存储与一致性负担，收益不明确。

### 复用聊天模型，约束输出

复用 `settings.llm.chat_model`，关闭 thinking，`max_tokens` 约 64，温度取低值。提示词要求"只基于给定对话、生成一句 15–40 字的中文追问，不要解释，不要 Markdown"。返回后清洗：去首尾引号/空白/换行，压缩连续空白，超过 50 字截断；清洗后为空则返回 null。不新增模型或密钥配置。

- 备选：新增 `SUGGESTION_MODEL` 配置——目前没有更便宜/更快的可用模型，先不加；后续需要时再引入可选变量。
- 备选：规则模板兜底——可作为模型失败时的降级，但模板问题与上下文无关，容易误导，暂不采用。

### 超时与失败静默

用 `asyncio.wait_for` 包住模型调用，超时 8 秒；任何异常、超时、空输出都返回 200 + `null`，不重试、不写日志全文（只记"生成失败/为空"和耗时）。

### 前端是否采纳由请求时序决定

建议请求只在该会话的助手回复正常结束（收到 `done` 且无中断、无错误）后触发一次；聊天流是否正常结束用局部标志记录，不依赖异步的 `sending` 状态。请求带 `AbortController`，并用递增序号丢弃过期响应。

- 备选：在 `onDone` 里直接请求——`onDone` 早于 `finally` 的清理，且无法区分中断/错误，容易在弹中断卡片时也触发建议。

### ghost text 用输入框内叠加层

在 `.chat-composer` 内、`TextArea` 之后渲染绝对定位的 `<div class="composer-suggestion">`，与 TextArea 使用相同内边距与字号，`pointer-events: none`，仅在输入为空且存在建议时渲染；文本单行省略（`text-overflow: ellipsis`）。建议显示期间临时隐藏原生 placeholder 以避免文字重叠，清除建议后恢复。

- 备选：用建议替换 `placeholder`——实现最简，但吞掉了真实提示语，也无法同时展示"Tab 采纳"操作提示。
- 备选：输入框下方提示条——视觉上不像可采纳输入，与参考交互差异大。

采纳通过 TextArea 的 `onKeyDown`：当输入为空、存在建议、且不在 IME 组合输入中（`event.nativeEvent.isComposing === false`），按 Tab 或 ArrowRight 时 `preventDefault()`，把建议写入输入并清空建议；之后的 Enter 走现有发送逻辑。`.composer-hint` 在有建议时追加"Tab 采纳建议"的提示。

### 建议的清除规则

在开始输入、发送消息、`openThread` / `newThread`、收到中断、收到错误、组件卸载时清除建议并 abort 未完成请求；切换会话时同时递增请求序号，防止旧响应回填。

### 两层关闭机制

- 全局开关：`LLMSettings` 增加 `suggestion_enabled`（alias `CHAT_SUGGESTION_ENABLED`，默认 `True`）。关闭时建议路由在校验归属前直接返回 `{"suggestion": null}`，既省一次模型调用，也让前端沿用"null 即不展示"的既有逻辑。
- 用户开关：顾问页读取 `localStorage` 的 `wattsentry_suggestion_enabled`（缺省视为开启），关闭时跳过请求与渲染；切换控件放在 `.composer-hint` 行，始终可见，点击立即清除或恢复建议。偏好只写本地，不调用后端。
- 备选：用户偏好落库（`profile` 增加字段）——跨设备一致，但需要数据库迁移，而项目的初始化脚本不会重放，成本高于收益。
- 备选：只做全局开关——运维可停用，但单个用户无法自主关闭打扰，不满足开关需求。

## Risks / Trade-offs

- [中文输入法组合输入期间误拦截 Tab/→] → 检查 `isComposing`，组合输入中不处理快捷键；输入值变化本身会清除建议。
- [建议请求烧模型 token] → 每条回复最多一次、上下文与输出硬限制；后续若发现滥用，再在路由层加每用户频率限制。
- [建议与用户意图不符] → 建议只填入输入框、不自动发送，用户可编辑；采纳率低时只影响体验，不影响主流程。
- [ghost text 与 autoSize 高度/换行错位] → 截图验证 1–4 行输入框、390px 与 1440px 视口；文本单行省略，避免多层换行。
- [并发读取 checkpointer 时主请求正在写入] → 建议只在回复结束后请求，且失败静默；不做线程锁，避免建议请求触发 `CHAT_BUSY`。
- [localStorage 偏好只对当前浏览器生效，换设备或清缓存会恢复默认开启] → 可接受；若后续要求跨设备一致，再迁移到用户偏好接口，不阻塞本次变更。

## Migration Plan

纯增量：先发布后端端点，再发布前端。新增的 `CHAT_SUGGESTION_ENABLED` 默认开启，旧部署无需改动 `.env`；无数据库迁移、无数据回填。回滚时移除前端调用即可；后端保留一个未被调用的只读端点也安全。

## Open Questions

无。
