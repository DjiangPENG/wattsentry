# Tasks

## 1. 数据库与配置

- [x] 1.1 编写 `users` 增量迁移（`password_hash`、`role`、`last_login_at`）并同步 `deploy/wattsentry/postgres/init/01-init-schema.sql`，验证新列存在且 `demo` 用户原记录保留
- [x] 1.2 在 `app/core/config.py` 增加 JWT、Cookie、CSRF、注册限流与 `ALLOWED_ORIGINS` 配置，更新 `.env`/`.env.example`，验证缺少 `JWT_SECRET` 时启动明确失败
- [x] 1.3 新增 `User` ORM 模型与 repository（按 id/username/email 查询），验证能读取 `demo` 用户，且 `password_hash` 为空时登录被拒绝

## 2. 认证后端

- [x] 2.1 实现 Argon2 密码哈希/校验与 JWT 签发/解析，单元测试覆盖正确密码、错误密码、Token 往返和过期 Token 拒绝
- [x] 2.2 实现 CSRF 服务：`GET /auth/csrf` 下发可读 Cookie，校验 `X-CSRF-Token` 与 Origin，测试缺失、值不匹配、跨站 Origin 均返回 403
- [x] 2.3 实现 `POST /api/v1/auth/register`，测试注册成功自动下发会话 Cookie、用户名/邮箱重复返回 409、弱密码被拒绝、配置邀请码时缺失邀请码被拒绝
- [x] 2.4 实现 `POST /api/v1/auth/login`，测试成功响应设置 HttpOnly/Secure/SameSite=Lax 会话 Cookie，错误密码与不存在用户返回统一 401，停用用户返回 401
- [x] 2.5 实现 `GET /api/v1/auth/me` 与 `POST /api/v1/auth/logout`，测试有效会话返回用户、无会话返回 401、退出后 Cookie 被清除且后续请求 401
- [x] 2.6 实现注册与登录失败限流（进程内），测试超过阈值返回 429，并在窗口结束后恢复
- [x] 2.7 实现 `get_current_user` 依赖（从 Cookie 解析 JWT、加载用户、检查状态），测试无 Cookie、过期/篡改 Cookie 均返回 401

## 3. 路由与用户隔离

- [x] 3.1 `chat_thread` 路由改用 `get_current_user` 并移除 `x-user-id`，测试 A 只看到自己的列表，B 对 A 的会话重命名/删除/历史查询返回 404
- [x] 3.2 `chat` 路由与 Service 改用 `get_current_user`，测试无会话 Cookie 返回 401、跨用户会话在建立流之前返回 404、伪造 `x-user-id` 不生效
- [x] 3.3 校验方案归属：助手保存方案时使用会话用户，测试 `ops_plans.user_id` 等于当前用户，客户端伪造用户标识不能写入他人名下
- [x] 3.4 双用户集成测试：A/B 各自注册并创建会话，互相不可见；文档列表对两个用户返回相同集合

## 4. 前端登录、注册与 CSRF

- [x] 4.1 `auth.ts` 移除 localStorage Token，改为启动时调用 `/auth/me` 确认会话并清理旧存储键，验证刷新后保持登录、未登录进入登录入口
- [x] 4.2 `api.ts` 统一 `credentials: 'include'`，实现 CSRF Cookie 读取与 `X-CSRF-Token` 注入，新增 `register`/`login`/`logout`/`getCurrentUser`，401 抛出可识别错误；`npm run build` 通过
- [x] 4.3 `AuthModal` 改为真实用户名/密码登录，移除演示预填，增加 loading 与错误提示，验证错误密码显示提示、正确密码进入工作台
- [x] 4.4 新增 `/register` 注册页，包含用户名、邮箱、显示名、密码和可选邀请码，验证注册成功后自动登录并跳转 `/advisor`
- [x] 4.5 `App`、`AdvisorPage`、`HomePage` 适配 Cookie 会话、401 退出和退出接口，验证退出后会话失效；移除所有 `userId` 参数
- [x] 4.6 运行前端构建与 lint，检查产物中不再使用 localStorage 存 Token，也不包含 `DEFAULT_SESSION`

## 5. TLS 与部署

- [x] 5.1 编写 `deploy/tls/generate-certs.sh`，生成本地 CA 与服务器证书（SAN 包含 `192.168.20.141`、`DJP`、`127.0.0.1`、`localhost`），验证 `openssl verify` 通过且 SAN 正确
- [x] 5.2 新增 nginx TLS 配置，监听 8443、挂载 `frontend/dist`、`/api` 代理到 `127.0.0.1:8300` 且关闭缓冲，验证 HTTPS 首页和 `/api/v1/documents` 正常
- [x] 5.3 在 Windows 管理员 PowerShell 添加 8443 入站规则（仅 `192.168.20.0/22`），验证局域网可访问；若 mirrored 模式仍不通，添加 8443 到 `127.0.0.1:8443` 的 portproxy 并验证
- [x] 5.4 编写客户端 CA 安装说明（Windows/macOS/iOS/Android），在一台客户端安装后验证浏览器无证书警告
- [x] 5.5 HTTPS 端到端验证：注册、登录、`/auth/me`、CSRF、退出；检查 `Set-Cookie` 中会话 Cookie 为 HttpOnly/Secure/SameSite，且不存在明文 HTTP 入口

## 6. 验收与回滚

- [x] 6.1 运行认证与隔离测试集，覆盖注册、登录、错误密码、不存在用户、过期 Cookie、停用用户、CSRF 缺失/不匹配、跨用户 404、`x-user-id` 忽略，全部通过
- [x] 6.2 浏览器双用户验收：A 注册并创建会话/方案，B 注册后看不到也不能访问；记录截图或日志
- [x] 6.3 检查旧数据：`demo` 的历史会话仍在数据库，新注册用户列表为空；两个用户的文档库一致
- [x] 6.4 安全检查：`JWT_SECRET` 未提交、未出现在日志/响应；会话 Cookie 不可被 JavaScript 读取；CSRF Token 不包含会话信息
- [x] 6.5 回滚演练：停止 nginx TLS，恢复旧前后端与 8088 HTTP，确认新增列不破坏数据；记录结果
- [x] 6.6 更新 README，补充注册/登录、证书生成与安装、8443 防火墙/portproxy、`JWT_SECRET` 与本地调试注意事项

## Workflow follow-up

- 运行 `openspec validate multi-user-auth --strict` 并在全部任务完成后归档。
- 证书到期轮换、登录限流跨实例化和邮箱验证作为后续独立变更。
