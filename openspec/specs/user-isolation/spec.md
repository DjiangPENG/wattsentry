# user-isolation Specification

## Purpose

定义登录用户之间的数据边界，确保会话、对话历史和方案只能由所属用户访问，未登录或跨用户请求被拒绝，同时保持知识库文档对访问者共享。

## Requirements

### Requirement: 会话列表按用户隔离

会话列表接口 SHALL 只返回当前会话 Cookie 对应用户的会话，不得返回其他用户的会话。

#### Scenario: 只看到自己的会话

- **WHEN** 用户 A 请求会话列表
- **THEN** 返回结果中不包含用户 B 创建的任何会话

#### Scenario: 新用户列表为空

- **WHEN** 新建且从未创建会话的用户请求列表
- **THEN** 返回空列表，不出现演示用户的旧会话

### Requirement: 会话操作按用户隔离

重命名、删除、读取历史和发起对话 SHALL 校验目标会话属于当前会话 Cookie 用户；跨用户访问 MUST 返回 404，且不得泄露该会话是否存在。

#### Scenario: 跨用户读取历史被拒绝

- **WHEN** 用户 A 使用用户 B 的会话 ID 请求历史消息
- **THEN** 返回 404，不返回任何消息内容

#### Scenario: 跨用户删除被拒绝

- **WHEN** 用户 A 尝试删除用户 B 的会话
- **THEN** 返回 404，用户 B 的会话保持不变

#### Scenario: 跨用户发起对话被拒绝

- **WHEN** 用户 A 使用用户 B 的会话 ID 发起对话
- **THEN** 在建立流之前返回 404，不调用模型

### Requirement: 对话身份只来自会话 Cookie

对话与会话接口 SHALL 从 会话 Cookie 解析当前用户；请求头 `x-user-id`、请求体或查询参数中的用户标识 MUST 被忽略，且不能覆盖 会话 Cookie 身份。

#### Scenario: 伪造用户头无效

- **WHEN** 已登录用户携带 `x-user-id` 指向另一个用户
- **THEN** 系统仍按会话 Cookie 用户处理，`x-user-id` 不生效

#### Scenario: 未登录不能对话

- **WHEN** 未携带有效会话 Cookie 的客户端请求对话
- **THEN** 返回 401，不建立流、不调用模型

### Requirement: 方案归属隔离

保存方案时，方案及其方案项 SHALL 归属 会话 Cookie 对应的用户；任何客户端提供的用户标识都不能让方案写入其他用户名下。

#### Scenario: 方案写入当前用户

- **WHEN** 已登录用户通过助手生成并确认方案
- **THEN** `ops_plans.user_id` 等于会话 Cookie 用户 ID

#### Scenario: 不能替他人创建方案

- **WHEN** 用户请求把方案保存到另一个用户名下
- **THEN** 系统忽略该指定，方案仍归属当前会话 Cookie 用户

### Requirement: 知识库文档保持共享

文档列表、文档详情和知识库检索 SHALL 对所有访问者保持一致，不按用户过滤；登录只用于隔离会话、对话和方案。

#### Scenario: 不同用户看到相同文档

- **WHEN** 两个不同用户分别请求文档列表
- **THEN** 两者得到相同的公开文档集合
