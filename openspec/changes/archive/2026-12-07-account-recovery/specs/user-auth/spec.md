# Spec Delta

## MODIFIED Requirements

### Requirement: 自助注册

`POST /api/v1/auth/register` SHALL 接收用户名、邮箱、显示名和密码，创建状态为 `active` 的账号并自动建立会话；用户名 MUST 在不区分大小写的前提下唯一，邮箱 MUST 唯一，密码 MUST 满足最小长度要求。注册成功后 MUST 异步发送邮箱验证邮件；邮箱未验证 MUST NOT 阻止用户登录。

#### Scenario: 注册成功并自动登录

- **WHEN** 新用户提交合法且未占用的用户名、邮箱、显示名和密码
- **THEN** 系统创建账号、设置会话 Cookie，并返回当前用户摘要

#### Scenario: 注册后发送验证邮件

- **WHEN** 账号创建成功
- **THEN** 系统向注册邮箱异步发送验证邮件，且邮件发送失败不回滚账号创建

#### Scenario: 用户名或邮箱重复

- **WHEN** 注册时使用已存在的用户名或邮箱
- **THEN** 返回 409 和明确提示，不创建重复账号

#### Scenario: 用户名仅大小写不同

- **WHEN** 注册时使用的用户名与已有用户名仅大小写不同（如 `Alice` 与 `alice`）
- **THEN** 返回 409 和明确提示，不创建重复账号

#### Scenario: 密码不符合要求

- **WHEN** 注册密码短于最小长度
- **THEN** 返回 422 或 400，账号不创建

#### Scenario: 可选邀请码

- **WHEN** 服务端配置了 `REGISTRATION_INVITE_CODE` 且请求未提供正确邀请码
- **THEN** 注册被拒绝；未配置邀请码时允许公开注册

### Requirement: 登录与 HttpOnly 会话 Cookie

`POST /api/v1/auth/login` SHALL 校验用户名和密码，用户名匹配 MUST 不区分大小写；成功后通过 `Set-Cookie` 下发 HttpOnly、Secure、SameSite=Lax 的会话 Cookie；响应正文 MUST NOT 包含 Token 或密码哈希。登录接受 1–80 个字符的用户名，以兼容存量账号。会话 MUST 与用户当前的会话版本绑定，版本变化后旧会话 MUST 失效。

#### Scenario: 正确凭据登录成功

- **WHEN** 用户提交正确的用户名和密码
- **THEN** 返回 200、当前用户摘要，并设置 HttpOnly 会话 Cookie

#### Scenario: 用户名大小写不同仍可登录

- **WHEN** 账号用户名为 `Alice`，登录时提交 `alice` 或 `ALICE`
- **THEN** 返回 200 并建立同一账号的会话

#### Scenario: 存量用户名可继续登录

- **WHEN** 存量账号的用户名为纯数字或不足 2 个字符（如 `123`）
- **THEN** 用户仍可使用该用户名登录

#### Scenario: 会话版本变化后旧会话失效

- **WHEN** 用户完成密码重置，会话版本发生变化
- **THEN** 使用旧版本签发的会话 Cookie 访问受保护接口返回 401

#### Scenario: 错误凭据被拒绝

- **WHEN** 用户提交错误密码或不存在的用户名
- **THEN** 返回统一的 401 提示，不设置会话 Cookie

### Requirement: 当前用户与退出

`GET /api/v1/auth/me` SHALL 返回当前会话对应的用户摘要，摘要 MUST 包含邮箱验证状态；`POST /api/v1/auth/logout` SHALL 清除会话与 CSRF Cookie。

#### Scenario: 获取当前用户

- **WHEN** 已登录用户请求 `/auth/me`
- **THEN** 返回当前用户的 id、用户名、邮箱、显示名和邮箱验证状态

#### Scenario: 未登录访问当前用户

- **WHEN** 未携带有效会话 Cookie 的客户端请求 `/auth/me`
- **THEN** 返回 401

#### Scenario: 退出后会话失效

- **WHEN** 用户调用退出接口
- **THEN** 会话 Cookie 被清除，后续受保护请求返回 401

## ADDED Requirements

### Requirement: 邮箱验证

用户 SHALL 能验证注册邮箱。验证令牌 MUST 一次性使用、24 小时有效，服务端 MUST 只存储令牌哈希；验证成功后系统 MUST 记录验证状态与时间。

#### Scenario: 完成邮箱验证

- **WHEN** 用户点击验证邮件中的有效链接并提交令牌
- **THEN** 系统将该邮箱标记为已验证，并返回验证成功

#### Scenario: 验证令牌过期或已使用

- **WHEN** 用户提交已过期或已使用过的验证令牌
- **THEN** 系统拒绝请求，邮箱验证状态保持不变

#### Scenario: 未验证用户可继续使用

- **WHEN** 用户尚未验证邮箱但正常登录
- **THEN** 登录成功，同时界面提示验证邮箱

#### Scenario: 验证后提示消失

- **WHEN** 用户完成邮箱验证后再次获取当前用户信息
- **THEN** 邮箱验证状态为已验证，验证提示不再出现

### Requirement: 密码重置

用户 SHALL 能通过注册邮箱重置密码。重置请求 MUST 返回统一响应，不得暴露邮箱是否已注册；重置令牌 MUST 一次性使用、30 分钟有效，服务端 MUST 只存储令牌哈希；重置成功后 MUST 更新密码并使该用户的所有旧会话失效。

#### Scenario: 已注册邮箱收到重置邮件

- **WHEN** 用户提交已注册的邮箱
- **THEN** 系统发送包含重置链接的邮件，并返回与邮箱不存在时相同的响应

#### Scenario: 未注册邮箱不发送邮件

- **WHEN** 用户提交未注册的邮箱
- **THEN** 系统不发送邮件，但仍返回相同响应

#### Scenario: 重置令牌过期或重复使用

- **WHEN** 用户提交已过期或已使用过的重置令牌
- **THEN** 系统拒绝请求，密码保持不变

#### Scenario: 重置成功后旧会话失效

- **WHEN** 用户使用有效令牌完成密码重置
- **THEN** 密码更新，所有旧会话立即失效，用户需使用新密码重新登录

#### Scenario: 新密码可登录

- **WHEN** 用户在重置后使用新密码登录
- **THEN** 登录成功，旧密码不再可用

### Requirement: 邮箱相关请求限流

验证邮件重发与密码重置请求 MUST 限流，超过阈值时返回 429；密码重置请求的限流 MUST 同时考虑目标邮箱与来源 IP。

#### Scenario: 验证邮件重发过频

- **WHEN** 同一用户在时间窗口内重复请求发送验证邮件超过阈值
- **THEN** 返回 429，不发送新邮件

#### Scenario: 密码重置请求过频

- **WHEN** 同一邮箱或来源 IP 在时间窗口内请求密码重置超过阈值
- **THEN** 返回 429，不发送新邮件
