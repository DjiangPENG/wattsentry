# Proposal

## Why

注册用户名的校验规则是「3 到 80 个字符」，且没有字符集与大小写规则：两个汉字的常见用户名（如「樱信」）会被直接拒绝，同时空格、emoji、符号都能注册，`Alice` 与 `alice` 还会成为两个独立账号。这既不符合常见用户名规范，也让登录标识难以预期。

## What Changes

- 注册用户名改为 2–32 个字符（先 trim、NFKC 规范化，再按 Unicode 码点计数），允许汉字（U+4E00–U+9FFF）、ASCII 字母、数字、下划线和连字符，允许数字开头。
- 用户名唯一性与登录匹配改为大小写不敏感：注册查重按 `lower(username)`，登录查询按 `lower(username)` 匹配，登录限流 key 同样小写化。
- 新增幂等迁移，为 `users(username)` 建立 `lower(username)` 唯一索引；保留原有 `UNIQUE(username)` 约束。
- 登录接口保持 1–80 的宽松长度限制，存量账号（含纯数字、长 ID 风格用户名）继续可登录。
- 前端注册表单同步长度与字符集校验，并更新错误文案。
- 行为变化：大小写不同的同名注册从此返回 409，而不再创建第二个账号；现有账号不受影响。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `user-auth`: 注册用户名规则从「仅长度 3–80」改为「长度、字符集、规范化与大小写不敏感唯一性」的完整规则，并明确登录按大小写不敏感匹配。

## Impact

- 后端：`app/modules/auth/schemas.py`、`app/modules/auth/repository.py`、`app/modules/auth/router.py`；`tests/test_auth_fake.py` 及新增规则用例。
- 数据库：新增 `deploy/wattsentry/postgres/migrations/002_username_rules.sql`（幂等，建立 `lower(username)` 唯一索引）。
- 前端：`src/RegisterPage.tsx` 的长度与字符集校验、提示文案。
- API：`POST /api/v1/auth/register` 的 422 校验条件变化；`POST /api/v1/auth/login` 的匹配语义变化；请求/响应结构不变。
- 不受影响：显示名、邮箱规则、会话与 CSRF 机制、既有账号的登录能力。
