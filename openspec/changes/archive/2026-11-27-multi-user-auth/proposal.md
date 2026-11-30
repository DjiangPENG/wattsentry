# Proposal

## Why

WattSentry 目前用前端写死的演示用户和 `x-user-id` 请求头识别身份，所有局域网用户共享同一个 `user_id=1`，会话、历史和方案无法隔离，而且任何人都能伪造请求头。多人使用需要真实账号、服务端会话、CSRF 防护和加密传输，否则凭据与个人数据会在局域网中明文暴露。

## What Changes

- 新增注册页与登录页：用户可自助注册（用户名、邮箱、显示名、密码），注册成功后自动登录；注册与登录都有限流，可选邀请码。
- 会话改为 **HttpOnly + Secure + SameSite Cookie**，JWT 只放在 Cookie 中，前端不再保存或读取 Token。
- 新增 CSRF 防护：服务端下发可读的 CSRF Cookie，所有 POST/PATCH/DELETE 请求必须携带匹配的 `X-CSRF-Token`，并校验 Origin。
- **BREAKING**：移除对 `x-user-id` 请求头的信任，所有会话/对话接口改为从 Cookie 会话解析当前用户；未登录返回 401。
- 用户隔离：会话列表、历史、对话流和方案读写只能访问当前用户数据；跨用户访问返回 404。
- 新增 TLS：使用 nginx 终止 HTTPS，提供本地 CA 与服务器证书，局域网通过 `https://<host>:8443` 访问；不再提供明文 HTTP 入口。
- 数据库 `users` 表增加密码哈希、角色、最后登录时间；初始化脚本与现有库迁移同步。

## Capabilities

### New Capabilities

- `user-auth`: 自助注册、登录、HttpOnly 会话 Cookie、CSRF 防护、当前用户解析、退出登录和注册/登录限流。
- `user-isolation`: 登录用户只能访问自己的会话、对话历史、对话流和方案；未登录与跨用户访问的拒绝行为。
- `tls-transport`: HTTPS-only 访问、Secure Cookie 属性、证书覆盖范围与客户端信任要求，确保凭据不经过明文 HTTP。

### Modified Capabilities

无。现有 `storage-ops-advisor` 与 `storage-ops-knowledge-base` 的业务行为不变，身份与传输约束由新能力承担。

## Impact

- 数据库：`users` 增加 `password_hash`、`role`、`last_login_at`；现有库增量迁移，初始化脚本同步。
- 后端：新增认证模块（注册、登录、Cookie 会话、CSRF、当前用户依赖、限流）；`chat`、`chat-thread` 路由改用 Cookie 会话；配置增加 JWT、Cookie、CSRF、TLS 相关项。
- 前端：新增注册表单；`AuthModal` 改为真实登录；`auth.ts`/`api.ts` 改为 Cookie + CSRF，不再使用 localStorage Token；401 自动回到登录。
- 部署：新增 nginx TLS 配置、证书生成脚本、8443 防火墙规则；局域网客户端需要信任项目 CA。
- 接口：新增 `/api/v1/auth/register`、`/login`、`/logout`、`/me`、`/csrf`；移除 `x-user-id` 依赖。
- 依赖：`pyjwt`、`pwdlib[argon2]` 已声明；TLS 使用现有 `nginx:latest` 镜像与本机 openssl，不新增运行时依赖。
- 不在本次范围：OAuth/SSO、邮箱验证、找回密码、角色与细粒度权限、刷新 Token、服务端 Token 吊销、公网 CA/域名、跨实例共享限流。
