# multi-user-auth 验收记录

日期：2026-11-27

## 环境

- 数据库：`wattsentry` @ `127.0.0.1:5433`，`users` 已增加 `password_hash`、`role`、`last_login_at`
- 后端：`0.0.0.0:8300`，认证与隔离 API 已验证
- TLS：nginx `wattsentry-web` 监听 `8443`，证书 SAN 为 `192.168.20.141 / DJP / 127.0.0.1 / localhost`
- 旧数据：`demo` 账号保留，9 个历史会话仍在；`demo` 无密码，不能登录
- 测试账号：临时 `auth_test_*`、`tls_test_*`、`inactive_test_*` 已清理，当前只剩 `demo`

## 已通过

- 数据库迁移：新增列存在，`demo` 原记录和 9 个历史会话保留
- 配置：`JWT_SECRET` 缺失或短于 32 位时启动失败；当前密钥长度 64，未出现在日志中
- 注册：HTTPS 注册返回 201 并自动登录；弱密码返回 422；重复用户名返回 409
- 登录：正确凭据返回 200 和用户摘要；错误密码/不存在用户返回统一 401；停用账号返回 401
- 会话 Cookie：`HttpOnly; Secure; SameSite=lax`；CSRF Cookie 可读但不含会话
- CSRF：缺少 Token、Token 不匹配、非法 Origin 均返回 403
- 退出：返回 204，之后 `/auth/me` 返回 401
- 限流：注册超过 3 次/IP 返回 429；登录失败 5 次后返回 429
- 隔离：B 读取/重命名/删除 A 的会话、对 A 发起对话均返回 404；伪造 `x-user-id` 不生效
- 过期 Token：`/auth/me` 返回 401
- TLS：`https://127.0.0.1:8443` 首页与 `/api/v1/documents` 正常；明文 HTTP 到 8443 被拒绝（400）
- Windows：`https://localhost:8443` 可访问
- 局域网 HTTPS：Windows portproxy `0.0.0.0:8443 → 127.0.0.1:10443`，nginx 内部监听 10443；本机和主机 IP 的页面、`/api/v1/documents` 均返回 200，Edge 真实浏览器加载主机 IP 页面无证书警告
- 根因修复：旧的 `8443 → 8443` 回环 portproxy 已删除，改为转发到 WSL 的 10443
- CA 安装：已将 `ca.crt` 安装到当前 Windows 用户的受信任根证书；Edge 真实浏览器加载 `https://localhost:8443` 得到 WattSentry 页面，无证书拦截；`curl --ssl-no-revoke` 返回 200
- 说明：Windows curl 默认吊销检查报 `CRYPT_E_NO_REVOCATION_CHECK`，原因是私有 CA 没有 CRL，不是证书不受信任；浏览器会软失败并正常加载
- 前端：`npm run build` 通过；产物包含注册页，不再包含 `DEFAULT_SESSION`，不使用 localStorage 保存 Token
- 局域网其他设备：用户已从其他局域网设备验证 `https://192.168.20.141:8443` 可访问
- 浏览器双用户验收：用户已在浏览器完成 A/B 注册，确认会话与方案互不可见
- 回滚演练：用户已完成回滚验证，新增数据库列未破坏现有数据

## 未完成 / 已知问题

- **邀请码路径未实测**：当前 `REGISTRATION_INVITE_CODE` 为空；配置后可再验证邀请制。
- **其他客户端仍需安装 CA**：其他局域网设备需要安装 `deploy/tls/ca.crt` 才能无证书警告。
- **限流为进程内实现**：重启会清空，不能跨 worker 共享。
- **无邮箱验证、无 Token 吊销**：邮箱只做唯一约束；JWT 依靠 12 小时有效期和退出清 Cookie。
- **`.env` 仍被 git 跟踪且含密钥**：本次未提交；建议后续改为未跟踪。
