# Tasks

## 1. 后端用户名规则

- [x] 1.1 在 `app/modules/auth/schemas.py` 实现 `strip → NFKC → 长度 → 字符集` 管线，注册用户名限定 2–32 个码点、允许汉字/字母/数字/`_`/`-`，登录保持 1–80 但同样 trim + NFKC；验证：新增单测覆盖「樱信」通过、1 与 33 个字符被拒、emoji/空格/`@` 被拒、全角输入被规范化、首尾空白被忽略，运行 `pytest tests/test_auth_fake.py` 通过
- [x] 1.2 将 `UserRepository.get_by_username` 改为 `lower(username) = lower(:input)`，并让注册查重、登录查询共用该路径；验证：单测中用 `Alice` 注册后以 `alice` 登录返回 200，以 `ALICE` 重复注册返回 409
- [x] 1.3 将登录限流 key 改为 `login:{ip}:{lower(username)}`；验证：单测确认 `Alice` 与 `alice` 的失败共享同一计数，达到阈值后返回 429
- [x] 1.4 同步更新 `tests/test_auth_fake.py` 的 `FakeUserRepository` 为大小写不敏感匹配，并补齐上述用例；验证：`pytest tests/test_auth_fake.py -q` 全部通过

## 2. 数据库迁移

- [x] 2.1 新增 `deploy/wattsentry/postgres/migrations/002_username_rules.sql`，先查 `lower(username)` 冲突，再 `CREATE UNIQUE INDEX IF NOT EXISTS uq_users_username_lower ON users (lower(username));`；验证：对 `127.0.0.1:5433` 连续执行两次均成功，`\d users` 能看到该索引
- [x] 2.2 在 `deploy/wattsentry/postgres/init/01-init-schema.sql` 为新数据卷补上同名唯一索引，保持全新部署与迁移后的结构一致；验证：在临时库或 SQL 语法检查中确认脚本可执行，索引名与迁移一致

## 3. 前端校验与文案

- [x] 3.1 更新 `src/RegisterPage.tsx`：长度 2–32，自定义 validator 用 `Array.from(value).length` 计数并复用同一字符集正则，提示文案与后端一致；验证：`npm run build` 通过，且浏览器中「樱信」可提交、`ab` 可提交、emoji/空格/33 字符在表单层被拦截

## 4. 集成验证

- [x] 4.1 应用迁移并重启后端后，用真实接口验证：注册「樱信」返回 201，紧接以 `ALICE` 风格大小写变体重复注册返回 409，大小写变体登录返回 200；验证完成后删除本次创建的测试账号，避免污染数据
- [x] 4.2 运行全量 `pytest -q` 与前端 `npm run build`；验证：测试全部通过、构建无错误

## Workflow follow-up

- 部署时先执行 `002_username_rules.sql`，再重启后端、发布前端；回滚时删除 `uq_users_username_lower` 索引并回退应用版本。
- 等评审通过后归档本 change。
