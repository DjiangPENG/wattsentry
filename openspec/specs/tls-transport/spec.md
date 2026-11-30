# tls-transport Specification

## Purpose

定义 WattSentry 的 HTTPS 访问、Cookie 安全属性和证书信任要求，确保登录凭据、会话 Cookie 与业务数据不会通过明文 HTTP 传输。

## Requirements

### Requirement: HTTPS-only 访问

WattSentry 的网页与 API SHALL 通过 HTTPS 提供；系统 MUST NOT 在明文 HTTP 上提供登录、注册或受保护接口。

#### Scenario: 通过 HTTPS 正常访问

- **WHEN** 客户端使用 `https://<host>:8443` 打开页面
- **THEN** 页面加载成功，API 请求使用同源 HTTPS

#### Scenario: 不提供明文入口

- **WHEN** 客户端尝试通过 HTTP 访问应用端口
- **THEN** 请求被拒绝或重定向到 HTTPS，不返回登录页或业务数据

### Requirement: Cookie 安全属性

会话 Cookie SHALL 带有 `HttpOnly`、`Secure` 和 `SameSite=Lax`；CSRF Cookie SHALL 带有 `Secure` 和 `SameSite=Lax` 且允许前端读取，但 MUST NOT 携带会话令牌。

#### Scenario: 会话 Cookie 属性正确

- **WHEN** 用户登录成功
- **THEN** `Set-Cookie` 中的会话 Cookie 包含 `HttpOnly`、`Secure`、`SameSite=Lax`

#### Scenario: CSRF Cookie 可读但不含会话

- **WHEN** 前端读取 CSRF Cookie
- **THEN** 能读到随机 CSRF 值，但读不到会话 Cookie 或 JWT

### Requirement: 证书覆盖与客户端信任

服务器证书 SHALL 覆盖实际访问使用的主机 IP 或主机名；项目 SHALL 提供可安装的 CA 证书，使局域网客户端在信任后能够完成 TLS 握手且不出现证书警告。

#### Scenario: 覆盖访问地址

- **WHEN** 使用配置的 IP 或主机名访问
- **THEN** 证书主体备用名称包含该地址，浏览器不因名称不匹配报警

#### Scenario: 客户端信任 CA

- **WHEN** 客户端安装项目 CA 证书后访问
- **THEN** 浏览器完成握手且不要求跳过证书警告

### Requirement: 同源与混合内容

前端页面和 `/api` MUST 使用同一 HTTPS 源；页面 MUST NOT 向 HTTP 地址发起 API 请求。

#### Scenario: 无混合内容

- **WHEN** 页面在 HTTPS 下加载并调用文档或对话接口
- **THEN** 所有请求均为同源 HTTPS，不出现混合内容警告
