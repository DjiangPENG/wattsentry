# user-auth Specification

## Purpose

定义 WattSentry 的自助注册、登录、HttpOnly Cookie 会话、CSRF 防护与退出行为，使每个访问者拥有独立身份，并让受保护接口可靠识别当前用户。

## Requirements

### Requirement: 自助注册

`POST /api/v1/auth/register` SHALL 接收用户名、邮箱、显示名和密码，创建状态为 `active` 的账号并自动建立会话；用户名 MUST 在不区分大小写的前提下唯一，邮箱 MUST 唯一，密码 MUST 满足最小长度要求。

#### Scenario: 注册成功并自动登录

- **WHEN** 新用户提交合法且未占用的用户名、邮箱、显示名和密码
- **THEN** 系统创建账号、设置会话 Cookie，并返回当前用户摘要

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

### Requirement: 用户名格式

用户名 SHALL 在去除首尾空白并做 NFKC 规范化后校验与存储；长度 MUST 为 2–32 个 Unicode 码点，字符 MUST 仅包含汉字（U+4E00–U+9FFF）、ASCII 字母、数字、下划线或连字符，且 MAY 以数字开头。

#### Scenario: 两个汉字的用户名可注册

- **WHEN** 用户提交「樱信」作为用户名
- **THEN** 校验通过并创建账号

#### Scenario: 长度越界被拒绝

- **WHEN** 用户名规范化后少于 2 个或超过 32 个字符
- **THEN** 返回 422，账号不创建

#### Scenario: 非法字符被拒绝

- **WHEN** 用户名包含空格、emoji、`@` 或其他未允许的字符
- **THEN** 返回 422，账号不创建

#### Scenario: 全角字符被规范化

- **WHEN** 用户名包含全角字母或全角下划线
- **THEN** 系统以 NFKC 规范化后的等价 ASCII 形式存储，校验与唯一性均基于规范化结果

#### Scenario: 首尾空白被忽略

- **WHEN** 用户名前后带空白字符
- **THEN** 系统去除空白后按剩余内容校验与存储

### Requirement: 密码存储

系统 SHALL 只存储经过 Argon2 哈希的密码，MUST NOT 存储明文密码或在任何接口返回密码哈希；只有状态为 `active` 的账号可以登录。

#### Scenario: 创建账号时只保存哈希

- **WHEN** 用户注册或管理员创建账号
- **THEN** 数据库中只出现密码哈希，不出现明文密码

#### Scenario: 停用账号无法登录

- **WHEN** 账号状态不是 `active` 的用户提交登录
- **THEN** 系统返回 401，不建立会话

### Requirement: 登录与 HttpOnly 会话 Cookie

`POST /api/v1/auth/login` SHALL 校验用户名和密码，用户名匹配 MUST 不区分大小写；成功后通过 `Set-Cookie` 下发 HttpOnly、Secure、SameSite=Lax 的会话 Cookie；响应正文 MUST NOT 包含 Token 或密码哈希。登录接受 1–80 个字符的用户名，以兼容存量账号。

#### Scenario: 正确凭据登录成功

- **WHEN** 用户提交正确的用户名和密码
- **THEN** 返回 200、当前用户摘要，并设置 HttpOnly 会话 Cookie

#### Scenario: 用户名大小写不同仍可登录

- **WHEN** 账号用户名为 `Alice`，登录时提交 `alice` 或 `ALICE`
- **THEN** 返回 200 并建立同一账号的会话

#### Scenario: 存量用户名可继续登录

- **WHEN** 存量账号的用户名为纯数字或不足 2 个字符（如 `123`）
- **THEN** 用户仍可使用该用户名登录

#### Scenario: 错误凭据被拒绝

- **WHEN** 用户提交错误密码或不存在的用户名
- **THEN** 返回统一的 401 提示，不设置会话 Cookie

### Requirement: CSRF 防护

系统 SHALL 通过 `GET /api/v1/auth/csrf` 下发可被前端读取的 CSRF Cookie；所有 POST、PUT、PATCH、DELETE 请求 MUST 携带与该 Cookie 匹配的 `X-CSRF-Token` 头，并校验 `Origin` 是否在允许列表内。

#### Scenario: 缺少 CSRF 头被拒绝

- **WHEN** 已登录用户发起 POST/PATCH/DELETE 但未携带 `X-CSRF-Token`
- **THEN** 返回 403，不执行业务操作

#### Scenario: CSRF Token 不匹配

- **WHEN** 请求头中的 CSRF Token 与 Cookie 不一致
- **THEN** 返回 403，不执行业务操作

#### Scenario: 跨站 Origin 被拒绝

- **WHEN** 请求的 `Origin` 不在允许列表内
- **THEN** 返回 403，不处理请求

#### Scenario: 登录与注册同样受保护

- **WHEN** 客户端在未获取 CSRF Token 的情况下调用登录或注册
- **THEN** 返回 403，不创建会话或账号

### Requirement: 当前用户与退出

`GET /api/v1/auth/me` SHALL 返回当前会话对应的用户摘要；`POST /api/v1/auth/logout` SHALL 清除会话与 CSRF Cookie。

#### Scenario: 获取当前用户

- **WHEN** 已登录用户请求 `/auth/me`
- **THEN** 返回当前用户的 id、用户名、邮箱和显示名

#### Scenario: 未登录访问当前用户

- **WHEN** 未携带有效会话 Cookie 的客户端请求 `/auth/me`
- **THEN** 返回 401

#### Scenario: 退出后会话失效

- **WHEN** 用户调用退出接口
- **THEN** 会话 Cookie 被清除，后续受保护请求返回 401

### Requirement: 注册与登录限流

系统 SHALL 对注册和登录失败进行限流，超过阈值时返回 429；默认阈值 SHOULD 可配置。登录失败的用户名维度 MUST 按大小写不敏感归并计数。

#### Scenario: 连续登录失败被限流

- **WHEN** 同一用户名或来源 IP 在配置窗口内连续失败超过阈值
- **THEN** 返回 429，并停止继续校验密码

#### Scenario: 大小写变体共享失败计数

- **WHEN** 同一账号先后用 `Alice`、`alice` 等大小写变体连续失败
- **THEN** 这些失败计入同一阈值，超过后返回 429

#### Scenario: 注册频率过高被限流

- **WHEN** 同一来源 IP 在配置窗口内注册次数超过阈值
- **THEN** 返回 429，不创建账号
