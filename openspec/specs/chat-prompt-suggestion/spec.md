# chat-prompt-suggestion Specification

## Purpose

让顾问页在每轮回答后基于当前会话上下文向用户提供一句可直接采纳的追问建议，减少重复输入，并引导对话沿文档支撑的排障路径继续。

## Requirements

### Requirement: 建议生成接口

系统 SHALL 提供 `POST /api/v1/chat/suggestion`，接收 `thread_id`，仅当该会话属于当前登录用户时生成建议；请求 MUST 要求登录与 CSRF。响应 SHALL 为 `{"suggestion": string | null}`。

#### Scenario: 生成建议

- **WHEN** 已登录用户对自己有历史消息的会话请求建议
- **THEN** 系统读取该会话最近消息并返回一句中文追问建议

#### Scenario: 非本人会话

- **WHEN** 用户请求不属于自己的会话建议
- **THEN** 系统返回 404 且不说明该会话是否存在

#### Scenario: 未登录

- **WHEN** 未登录用户请求建议
- **THEN** 系统返回 401

### Requirement: 建议基于会话上下文

系统 SHALL 只依据该会话最近若干条消息生成建议，MUST NOT 引入会话之外的用户信息；建议 SHALL 为一句中文问题或追问，不超过 50 个字符，MUST NOT 包含引用标记、Markdown 或换行。

#### Scenario: 建议格式

- **WHEN** 接口返回非空建议
- **THEN** 建议为单行中文文本且不超过 50 个字符

#### Scenario: 上下文不足

- **WHEN** 会话最近消息为空或不足一轮完整问答
- **THEN** 系统返回 `suggestion: null`

### Requirement: 建议失败不影响主流程

建议生成 SHALL 在模型超时、调用失败或输出不可用时返回 `suggestion: null`，MUST NOT 让该接口返回 5xx，也 MUST NOT 影响正在进行的聊天流。

#### Scenario: 模型调用失败

- **WHEN** 建议模型超时或抛出异常
- **THEN** 接口返回 200 且 `suggestion` 为 null

#### Scenario: 不写入会话

- **WHEN** 用户生成或采纳建议
- **THEN** 会话历史、数据库与 checkpointer 中均不新增建议消息

### Requirement: 前端 ghost text 展示

顾问页 SHALL 在助手回复正常结束、输入框为空且无待确认中断与错误提示时请求并展示建议，以灰色 ghost text 叠加在输入框内；建议请求 MUST 异步且不阻塞聊天流收尾。

#### Scenario: 回复结束后展示

- **WHEN** 助手回复正常结束且输入框为空、无中断和错误
- **THEN** 输入框内出现灰色建议文本，发送按钮保持可用；清除建议后恢复原生 placeholder

#### Scenario: 输入框非空不展示

- **WHEN** 输入框已有用户输入
- **THEN** 不显示建议且不再请求新的建议

#### Scenario: 中断或错误时不展示

- **WHEN** 回复以中断、错误或请求失败结束
- **THEN** 不显示建议

#### Scenario: 请求失败静默

- **WHEN** 建议请求失败或超时
- **THEN** 前端不显示错误提示，保持原有输入体验

### Requirement: 建议的采纳与清除

用户 SHALL 能按 Tab 或右方向键把建议采纳为输入草稿，采纳后按 Enter 发送；用户开始输入、发送消息、切换或新建会话、出现中断或错误时，系统 MUST 清除建议并取消未完成的请求。

#### Scenario: Tab 采纳

- **WHEN** 输入框为空且显示建议时用户按下 Tab 或右方向键
- **THEN** 建议文本填入输入框、光标置于末尾，且不自动发送

#### Scenario: 采纳后发送

- **WHEN** 用户采纳建议后按下 Enter
- **THEN** 系统按普通消息发送该文本

#### Scenario: 开始输入清除

- **WHEN** 显示建议时用户开始输入任意字符
- **THEN** 建议立即消失

#### Scenario: 切换会话清除

- **WHEN** 用户切换或新建会话
- **THEN** 旧建议消失且旧请求被取消

### Requirement: 建议的关闭与恢复

系统 SHALL 提供全局配置 `CHAT_SUGGESTION_ENABLED`（默认开启），关闭时建议接口 SHALL 返回 `suggestion: null` 且前端 MUST NOT 展示建议。用户 SHALL 能在顾问页输入框提示区切换建议显示，偏好 SHALL 保存在当前浏览器；关闭后 MUST NOT 请求或展示建议，重新开启后恢复。

#### Scenario: 全局关闭

- **WHEN** 运维将 `CHAT_SUGGESTION_ENABLED` 设为 false
- **THEN** 建议接口返回 `suggestion: null`，前端不展示任何建议

#### Scenario: 用户关闭

- **WHEN** 用户通过输入框提示区的「建议 开/关」关闭建议
- **THEN** 偏好写入浏览器本地存储，之后回复结束不再请求或展示建议

#### Scenario: 用户重新开启

- **WHEN** 用户再次切换开启建议
- **THEN** 后续正常回复结束后恢复请求与展示建议

#### Scenario: 刷新后保持

- **WHEN** 用户关闭建议后刷新页面或重新进入顾问页
- **THEN** 开关保持关闭状态且不请求建议
