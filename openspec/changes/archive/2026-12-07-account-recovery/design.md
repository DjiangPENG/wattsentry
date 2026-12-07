# Design

## Context

现状见 proposal.md。影响设计的约束：

- 认证是无状态 JWT（HS256，12 小时），没有服务端会话表；受保护接口每次请求查库确认账号状态。
- 仓库没有任何邮件发送能力，也没有邮件相关配置。
- 部署是单进程 uvicorn；限流是进程内内存实现，重启即清空。
- 腾讯云 SES 对个人实名账号开放 API 发信，但新个人账号不能使用 SMTP；模板需审核，发信域名需 DNS 验证。
- 腾讯云「普通发送」的模板只支持**单一变量**；邮件主题不在模板中，由发送接口的 `Subject` 参数传入。
- 发信域名计划使用 `mail.wattsentry.com.de`，该域名的 DNS 托管在 Cloudflare。
- 修改邮箱目前立即生效且不验证；本期不改邮箱流程，但必须避免「已验证」状态在换邮箱后失真。

## Goals / Non-Goals

**Goals:**

- 补齐注册邮箱验证与密码重置两条闭环，且不阻塞现有注册/登录体验。
- 发信通道可配置、可切换，开发与测试不发真信。
- 密码重置能撤销所有旧会话，且不强制现有用户在部署时重新登录。
- 令牌一次性、短时、只存哈希，邮件链接不被邮件扫描器意外消费。

**Non-Goals:**

- 修改邮箱的验证流程（本期只清空验证状态，不发送确认邮件）。
- 登录/改密安全通知、MFA、审计日志、分布式限流。
- 多设备会话列表与单设备撤销。
- 邮件退信/投诉 webhook 的自动抑制列表。

## Decisions

### 1. 腾讯云 SES API + 模板，提供方通过配置切换

发信层定义统一接口（发送指定模板、主题与单个 `token` 变量给收件人），实现两个适配器：

- `log`：不调用外部服务，记录收件人、主题、模板与变量，供开发/测试使用。
- `tencent_ses`：调用 `tencentcloud-sdk-python-ses`，使用模板 ID、`Subject` 与 `TemplateData={"token": ...}` 发送。

腾讯云普通发送的模板只支持单一变量，因此模板正文把问候语、有效期写成固定文案，只保留 `{{token}}`。邮件主题不在模板里，由发送方按用途传入：验证邮件用「验证你的 WattSentry 邮箱」，重置邮件用「重置你的 WattSentry 密码」。

选择 API 模板而非 SMTP：个人实名新账号不能 SMTP；选择模板而非 Simple：Simple 需额外申请自定义内容权限，模板是个人账号默认可用路径。替代方案 Resend/Brevo 免企业资质，但对 163 等国内邮箱送达率不稳定，仅作为未来兜底，不进入本期实现。

### 2. 邮件在请求返回后异步发送，重试 3 次

注册/重置请求只负责落库与生成任务，邮件发送放到响应之后的异步任务中，失败按指数退避重试 3 次，最终结果写结构化日志。选择进程内异步而非引入队列/outbox：当前单进程部署，量级很小，保持依赖最少。

代价是进程重启会丢失尚未发出的邮件；密码重置与验证都允许用户重新触发，影响可控。若后续需要可靠性保证，再引入 `email_outbox` 表与独立 worker。

### 3. 令牌用数据库表存储，只存 SHA-256 哈希

新增 `auth_email_tokens`：

```
id, user_id, purpose(verify_email|reset_password),
token_hash(unique), expires_at, used_at, created_at
```

令牌由 `secrets.token_urlsafe(32)` 生成，明文只出现在邮件链接里。校验时对提交值做 SHA-256 后查询，消费用 `UPDATE ... WHERE used_at IS NULL RETURNING` 原子完成，避免并发复用。签发新令牌时把同一用户同一用途的旧令牌标记为失效。

选择数据库表而非 JWT：JWT 无法单次消费与撤销，也无法可靠记录使用时间。

### 4. 邮件链接把令牌放在 URL fragment

验证与重置链接形如 `https://<前端域名>/reset-password#token=...`。fragment 不会发送到服务器、不进入 nginx 访问日志；前端读取后通过 POST 提交。确认接口是 POST 而非 GET，邮件安全扫描器预取链接不会消费令牌。页面设置 `Referrer-Policy: no-referrer`，避免令牌经第三方资源泄露。

模板正文中的前端域名必须固定写死（只有 `{{token}}` 是变量），更换前端域名后需要重新提交模板审核；因此提交模板前先确定最终使用的域名。

### 5. 会话版本号：`users.token_version` + JWT `tv` 声明

JWT 增加 `tv`；鉴权时与 `users.token_version` 比较。缺失 `tv` 视为 0，因此部署后现有会话继续有效；密码重置时版本 +1，所有旧令牌立即失效。选择版本号而非会话表：一次撤销全部会话的实现最小，未来可在同一字段上支持「登出所有设备」。

### 6. 修改邮箱时清空验证状态

`PATCH /api/v1/profile` 修改邮箱成功后把 `email_verified_at` 置空。本期不发送新邮箱的验证邮件，用户会重新看到验证提示；这样避免旧邮箱的验证状态被错误沿用到新地址。

### 7. 重置请求统一响应，限流同时看邮箱与 IP

`POST /auth/password/reset/request` 无论邮箱是否存在都返回 204；只有存在且状态为 `active` 的账号才发信。限流键同时包含目标邮箱哈希与来源 IP，默认每邮箱 3 次/小时、每 IP 10 次/小时，阈值可配置。验证邮件重发默认每用户 1 次/5 分钟。

### 8. 配置项

```bash
EMAIL_PROVIDER=log|tencent_ses
APP_BASE_URL=https://<前端域名>
TENCENT_SES_REGION=
TENCENT_SES_SECRET_ID=
TENCENT_SES_SECRET_KEY=
TENCENT_SES_FROM_ADDRESS=no-reply@mail.<域名>
TENCENT_SES_TEMPLATE_VERIFY=
TENCENT_SES_TEMPLATE_RESET=
EMAIL_VERIFY_TTL_MINUTES=1440
PASSWORD_RESET_TTL_MINUTES=30
```

生产环境缺少必要配置时，发信适配器在首次使用时抛出明确错误；开发/测试默认 `log`。

## Risks / Trade-offs

- 进程内异步发送在重启时丢信 → 重试 + 用户可重新触发；后续用 outbox 表解决。
- 腾讯云模板审核需约 1 个工作日，且个人账号可能被拒 → 发信层已抽象，可切换到 Resend/Brevo 兜底；联调阶段使用 `log` 模式。
- 普通发送模板只支持单一变量，邮件里无法个性化用户名与有效期 → 文案固定为通用表述；若后续需要个性化，改用批量发送或申请 Simple 自定义内容权限（不在本期）。
- 模板正文硬编码前端域名，换域名需要重新审核 → 提交模板前确定最终域名；域名变更时同步更新模板并预留审核时间。
- 内存限流单进程有效，多实例部署会失效 → 在 README/设计中标注，扩容前换 Redis。
- 重置请求限流若仅按邮箱，可能被用于骚扰特定邮箱 → 同时按 IP 限流；响应始终统一，避免枚举。
- 邮件链接若被转发，令牌在有效期内可用 → 30 分钟有效期、一次性消费、重置后撤销所有会话。
- 现有账号邮箱未验证，换邮箱后需要重新验证 → 产品上以提示条引导，暂不阻塞使用。
- 腾讯云发信域名要求 DNS 记录正确；Cloudflare 中 MX/TXT 记录需保持「仅 DNS」，配错会导致验证失败或退信。

## Migration Plan

1. 执行 `003_account_recovery.sql`：给 `users` 增加 `email_verified_at`、`token_version`，创建 `auth_email_tokens` 及索引；全部幂等。
2. 配置 `EMAIL_PROVIDER=log` 部署后端与前端，确认验证/重置流程在日志模式下可用。
3. 完成腾讯云 SES 域名验证与模板审核后，切换 `EMAIL_PROVIDER=tencent_ses` 并用真实邮箱实测 QQ/163/企业邮箱的到达情况。
4. 回滚：切回 `log` 或回退应用版本；新增列与表可保留，不影响旧逻辑。
