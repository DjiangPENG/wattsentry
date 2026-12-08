# Spec Delta

## MODIFIED Requirements

### Requirement: 现有接口契约保持不变

前端 SHALL 只使用已记录的 `/api/v1` 端点，MUST NOT 新增或删除端点，除非该端点由对应能力的主 spec 明确定义。除中断协议升级与 `chat-prompt-suggestion` 定义的 `POST /api/v1/chat/suggestion` 外，MUST NOT 修改请求与响应字段；中断响应 SHALL 为 `[{id, value}]`，恢复请求的 `decision` SHALL 为 `{interrupt_id: value}` 映射。建议接口 MUST NOT 改变聊天流式接口的既有字段。

#### Scenario: 文档与会话数据来源不变

- **WHEN** 用户浏览文档库、查看最近会话或发送问题
- **THEN** 数据仍来自现有文档列表、会话列表、会话历史和聊天流式接口

#### Scenario: 登录流程复用现有接口

- **WHEN** 用户从开始页登录并继续提问
- **THEN** 认证、会话创建和消息发送复用现有登录、会话与聊天接口

#### Scenario: 中断协议按 id 传递

- **WHEN** 前端收到中断或提交中断恢复
- **THEN** 中断响应包含 `{id, value}`，恢复请求的 `decision` 以中断 id 为键，其他接口字段保持不变

#### Scenario: 建议接口作为已记录例外

- **WHEN** 前端在助手回复后请求追问建议
- **THEN** 只调用 `POST /api/v1/chat/suggestion` 并发送 `thread_id`，不改变聊天流式接口的请求或响应字段
