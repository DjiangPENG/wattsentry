# Proposal

## Why

顾问页目前只在首屏展示三条静态推荐问题，进入对话后用户需要自己重新组织追问。储能运维排障通常需要连续多轮（定位告警 → 查处置步骤 → 确认安全边界），每一步重新打字成本高，也容易偏离文档支撑的追问路径。参考 Claude Code 桌面版的 Prompt suggestions：助手回复结束后，输入框以灰色建议展示一句基于当前会话的追问，用户按 Tab 即可采纳。

## What Changes

- 新增后端建议接口 `POST /api/v1/chat/suggestion`，请求只带 `thread_id`：校验会话归属后，读取该会话最近若干条消息，调用轻量模型生成一句中文追问建议；模型失败、超时、空会话或消息不足时返回 `suggestion: null`，绝不返回 5xx。
- 前端顾问页在助手回复正常结束、输入框为空、且没有待确认中断或错误提示时，异步请求建议并以灰色 ghost text 叠加在输入框内展示。
- 建议支持 Tab 或右方向键采纳为输入草稿（不直接发送），采纳后 Enter 发送；用户开始输入、发送消息、切换/新建会话、出现中断或错误时立即清除建议。
- 建议请求异步且可取消，不阻塞聊天流收尾，也不占用会话互斥锁；同一轮回复最多请求一次。
- 建议是瞬时 UI 状态，不写入会话历史、不落库、刷新后不恢复。
- 提供全局配置开关 `CHAT_SUGGESTION_ENABLED`（默认开启）；关闭后建议接口始终返回 `suggestion: null`，前端不展示建议。
- 顾问页输入框提示区提供「建议 开/关」切换，偏好保存在浏览器 `localStorage`；关闭后不请求、不展示，重新开启后恢复。
- 修改 `frontend-experience` 的「现有接口契约保持不变」要求，为建议端点增加明确例外。
- 不新增数据库表、不改变 Milvus 集合、不引入新依赖。

## Capabilities

### New Capabilities

- `chat-prompt-suggestion`: 基于当前会话上下文生成一句追问建议，并在聊天输入框中以 ghost text 展示、支持键盘采纳与清除。

### Modified Capabilities

- `frontend-experience`: 「现有接口契约保持不变」由「不新增端点」放宽为允许本能力定义的聊天建议端点，其余契约约束保持不变。

## Impact

- 后端：`agent-service/app/modules/chat/`（router、schemas、建议生成服务）、`agent-service/app/agents/`（建议提示词）；复用 `settings.llm`，不新增密钥。
- 前端：`frontend/src/AdvisorPage.tsx`、`frontend/src/api.ts`、`frontend/src/types.ts`、`frontend/src/styles.css`。
- API：新增 `POST /api/v1/chat/suggestion`（登录 + CSRF），不修改现有聊天流式接口的请求与响应字段。
- 测试：`agent-service/tests/` 新增建议生成单测（mock 模型，不联网）；前端采纳与清除逻辑纳入手动/现有 e2e 验证。
- 配置：建议生成复用 `CHAT_MODEL`；新增可选变量 `CHAT_SUGGESTION_ENABLED`（默认 `true`）作为全局停用开关，不新增密钥；用户级偏好存在浏览器 `localStorage`，不写数据库。
