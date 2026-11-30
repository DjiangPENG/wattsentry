# Design

## Context

现状与约束（动机见 `proposal.md`）：

- 后端从 `x-user-id` 请求头取用户；前端 `AuthModal` 固定返回 `DEFAULT_SESSION`，没有密码校验。
- `users` 表已有 `id`、`username`、`email`、`display_name`、`status`、`created_at`，没有密码字段。
- `chat_threads`、`ops_plans`、`ops_plan_items` 已有 `user_id`，会话/对话服务已按 `user_id` 校验归属；`documents` 是共享知识库。
- 当前局域网通过 HTTP 访问 `192.168.20.141:8088`，没有 TLS，也没有 CSRF 防护。
- 本机已有 `nginx:latest` 镜像；WSL 使用 mirrored 网络；Windows 网络位置为 Public，需要单独的 8443 防火墙规则。
- `pyjwt` 与 `pwdlib[argon2]` 已声明；`openssl` 可用于生成本地 CA 与证书。

## Goals / Non-Goals

**Goals:**

- 自助注册与登录，身份由服务端 HttpOnly Cookie 会话决定。
- 所有状态变更请求具备 CSRF 防护。
- 会话、历史、对话和方案按用户隔离。
- 局域网通过 HTTPS 访问，凭据不经过明文 HTTP。
- 客户端可通过安装项目 CA 获得无警告的 HTTPS。

**Non-Goals:**

- 不做 OAuth/SSO、邮箱验证、找回密码、角色/细粒度权限。
- 不做刷新 Token、服务端 Token 吊销、多设备管理。
- 不做公网 CA 或公网域名；本次面向局域网 IP/主机名。
- 不实现跨实例共享的限流（Redis 等）。
- 不把知识库文档改成按用户隔离。

## Decisions

### 1. JWT 放入 HttpOnly Cookie，配合 CSRF 双提交

登录成功后在 Cookie 中写入 JWT（`wattsentry_session`），属性为 `HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=12h`。前端无法用 JavaScript 读取该 Cookie。

理由：HttpOnly 能显著降低 XSS 窃取会话的风险；JWT 仍然无状态，不需要服务端会话表。备选是 localStorage Bearer（被否，XSS 可直接窃取）和服务端 Session 表（需要额外存储与清理，当前规模不值得）。

### 2. CSRF 采用双提交 Cookie + Origin 校验

`GET /api/v1/auth/csrf` 生成随机 CSRF 值，写入可读 Cookie `wattsentry_csrf`（`Secure; SameSite=Lax`，非 HttpOnly）。所有 POST/PUT/PATCH/DELETE 必须携带 `X-CSRF-Token`，服务端用常量时间比较请求头与 Cookie，并校验 `Origin` 在 `ALLOWED_ORIGINS` 内。

登录、注册、退出也受 CSRF 保护；前端在打开登录/注册页时先获取 CSRF Cookie。`SameSite=Lax` 负责阻断跨站 POST，Origin 校验作为第二道防线。

备选：服务端同步 Token（需要会话存储）、只依赖 SameSite（对旧浏览器和同站子域不够稳），均不采用。

### 3. 公开注册页 + 限流 + 可选邀请码

新增 `/register` 页面和 `POST /api/v1/auth/register`。注册要求用户名、邮箱、显示名、密码；用户名和邮箱唯一；密码至少 8 位；注册成功后自动建立会话并跳转工作台。

防滥用：
- 同一 IP 每小时最多 3 次注册，超过返回 429。
- 同一用户名/IP 连续登录失败 5 次后锁定 15 分钟。
- 可选 `REGISTRATION_INVITE_CODE`：配置后注册必须携带邀请码，默认不配置。
- 不做邮箱验证（当前没有 SMTP）；邮箱只做唯一约束，风险在风险章节说明。

限流使用进程内存储（字典 + 时间窗口），单进程有效；重启会清空，不能跨 worker 共享。当前 uvicorn 单进程，满足局域网规模。

### 4. TLS 终止在 nginx，使用项目本地 CA

使用现有 `nginx:latest` 镜像，以 host 网络运行，监听 `8443 ssl`：

- 静态资源：挂载 `frontend/dist` 到 `/usr/share/nginx/html`。
- API：`location /api/` 代理到 `http://127.0.0.1:8300`，保留 `proxy_buffering off` 以支持 SSE。
- 证书：挂载 `deploy/tls/server.crt`、`server.key`、`ca.crt`。
- 不监听 80，不提供明文 HTTP 入口。

证书由 `deploy/tls/generate-certs.sh` 使用 openssl 生成：

- 本地 CA：`ca.key` + `ca.crt`。
- 服务器证书：SAN 包含 `IP:192.168.20.141`、`DNS:DJP`、`IP:127.0.0.1`、`DNS:localhost`。
- 有效期 397 天（兼容 Apple 平台限制）。
- 客户端安装 `ca.crt` 到受信任根证书后访问 `https://192.168.20.141:8443`。

备选：
- Caddy `tls internal` 更自动化，但需要额外镜像或下载，Docker Hub 受限。
- 公网 CA 无法为私有 IP 签发。
- Tailscale/Cloudflare Tunnel 会改变网络模型，超出局域网范围。

Windows 侧需要为 8443 添加入站规则；如果 mirrored 模式仍无法通过主机 IP 访问 WSL 监听，使用 `netsh interface portproxy` 将 8443 转发到 `127.0.0.1:8443`（需要管理员）。

### 5. 完全移除 `x-user-id`

会话与对话路由统一使用 `Depends(get_current_user)`，从 Cookie 解析 JWT 并加载用户；`x-user-id` 即使存在也被忽略。未登录返回 401，跨用户返回 404。

理由：保留兼容会让隔离形同虚设。该变更是 **BREAKING**，旧调用方必须改用 Cookie 会话。

### 6. 用户表增量迁移

`users` 增加：

| 列 | 说明 |
|---|---|
| `password_hash TEXT` | Argon2 哈希；旧 `demo` 行可为空 |
| `role VARCHAR(30) DEFAULT 'user'` | 预留角色，当前不参与鉴权 |
| `last_login_at TIMESTAMPTZ` | 登录成功时更新 |

迁移使用 `ADD COLUMN IF NOT EXISTS`；初始化脚本同步更新。`password_hash` 为空的账号不能登录。

### 7. 旧演示数据保留在 `demo` 名下

迁移不自动改归属。管理员可以给 `demo` 设置密码，或停用它；停用后旧会话/方案仍在数据库，但不属于任何活跃账号。新注册用户从空列表开始。

理由：自动把旧数据分给新用户会造成错配；保留原归属最安全。

### 8. 知识库文档继续共享

`documents`、文档详情和检索不按用户过滤。登录只保护会话、历史和方案。

### 9. 前端不保存 Token

前端不再使用 `localStorage` 保存 Token。登录态通过 `GET /api/v1/auth/me` 在启动时确认；CSRF 值从 `wattsentry_csrf` Cookie 读取。收到 401 时清空内存状态并跳转登录。

旧的 `wattsentry-auth-v1`/`wattsentry-auth-v2` 本地数据在启动时清理。

### 10. Cookie 与安全配置

新增配置：

| 变量 | 说明 |
|---|---|
| `JWT_SECRET` | 必填，HS256 签名密钥 |
| `JWT_EXPIRE_MINUTES` | 默认 720（12 小时） |
| `COOKIE_SECURE` | TLS 环境为 true；仅本地 HTTP 调试可为 false |
| `ALLOWED_ORIGINS` | 逗号分隔，例如 `https://192.168.20.141:8443` |
| `REGISTRATION_INVITE_CODE` | 可选；为空表示不要求邀请码 |
| `REGISTRATION_RATE_LIMIT` | 默认 3 次/小时/IP |
| `LOGIN_FAILURE_LIMIT` | 默认 5 次/15 分钟 |

Cookie 不设置 `Domain`，按主机绑定；用户应始终使用同一个地址（IP 或 `DJP`）访问，避免会话在两种主机名之间不共享。

## Risks / Trade-offs

- **客户端需要安装 CA** → 提供 `ca.crt` 与各平台安装说明；不安装会看到证书警告。证书轮换/过期需要重新分发。
- **证书绑定 IP，DHCP 变更会失效** → 给 192.168.20.141 做 DHCP 保留，或改用 `DJP` 主机名；SAN 同时包含两者。
- **进程内限流可被重启绕过、不能多 worker 共享** → 当前单进程可接受；扩容时改用 Redis 或反向代理限流。
- **CSRF 不能防 XSS** → HttpOnly 保护会话 Cookie，但 XSS 仍可以代表用户发请求；后续加 CSP、依赖审计与输入转义。
- **无邮箱验证** → 用户可以填写任意唯一邮箱；内部系统可接受，若需要可信身份再加邮件验证或管理员审核。
- **JWT 无法即时吊销** → 12 小时有效期 + 退出清 Cookie；需要即时吊销时引入 Token 版本/黑名单。
- **`JWT_SECRET` 泄露** → 只放 `.env`，不提交；轮换会使全部会话失效。
- **HTTP 调试与 Secure Cookie 冲突** → 仅本地 `localhost` 调试时设 `COOKIE_SECURE=false`，局域网必须 HTTPS。
- **Windows/WSL 端口可达性** → 8443 需要防火墙规则；mirrored 模式仍不通时用 portproxy 转发到 `127.0.0.1:8443`。

## Migration Plan

1. 生成 CA 与服务器证书，输出 `deploy/tls/ca.crt`、`server.crt`、`server.key`。
2. 新增 nginx TLS 配置，使用 host 网络监听 8443，挂载 `frontend/dist` 与证书，`/api` 代理到 `127.0.0.1:8300`。
3. Windows 管理员添加 8443 入站规则（仅限 `192.168.20.0/22`）；必要时添加 portproxy。
4. 执行 `users` 增量迁移并更新初始化脚本。
5. 在 `.env` 配置 `JWT_SECRET`、`COOKIE_SECURE=true`、`ALLOWED_ORIGINS` 等；本地 HTTP 调试才关闭 Secure。
6. 部署后端，验证注册、登录、CSRF、`/auth/me`、退出、401 和跨用户 404。
7. 构建并部署前端，验证 `/register`、登录、退出、401 自动退出。
8. 在客户端安装 `ca.crt`，用两个账号验证 HTTPS 下的隔离。
9. 停用或设置 `demo` 密码，确认旧数据归属。

回滚：停止 nginx TLS 入口，恢复旧后端/前端与 8088 HTTP 访问；数据库新增列是附加的，可保留；回滚会使新 Cookie 会话失效。

## Open Questions

无。TLS 使用 IP + `DJP` 双 SAN；如果后续获得内部域名或公网域名，再单独调整证书与 `ALLOWED_ORIGINS`。
