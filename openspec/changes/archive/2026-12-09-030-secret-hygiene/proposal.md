# Proposal

## Why

仓库里存在凭据形状的硬编码值：演练与冒烟脚本固定了测试账号口令，测试夹具使用 `secret-token-value` 之类字面量；同时应用配置为 `DB_PASSWORD` 保留了可用的默认口令。前者会让密钥扫描反复误报，后者在漏配环境变量时会静默使用已知口令连接数据库。现在建立统一规则和提交门禁，避免同类写法继续进入仓库。

## What Changes

- **BREAKING** 移除 `DatabaseSettings.password` 的默认值；未配置 `DB_PASSWORD` 时应用启动即失败，不再回退到 `wattsentry123`。
- **BREAKING** 将 `deploy/` 两个 compose 文件中的 Postgres、MinIO 密码从带默认值改为必填插值；缺少 `deploy/.env` 时启动失败，并在 `deploy/.env.example` 补齐 MinIO 变量。
- 演练与冒烟脚本的测试账号口令改为每次运行随机生成，错误口令由同一随机值派生。
- 测试与 E2E 中的假 JWT、API key、token、密码、CSRF 值改为运行时生成；断言引用生成后的变量，不再比较固定字面量。
- 在 `.githooks/pre-commit` 增加 `detect-secrets` 扫描暂存文件，命中即拒绝提交；仓库提供 `.secrets.baseline` 与必要的白名单。
- 更新启动文档，说明先复制 `deploy/.env.example`、并保证部署口令与 `agent-service/.env` 一致。
- 不对真实密钥做轮换，也不改写 git 历史：本次排查未发现真实凭据泄漏。

## Capabilities

### New Capabilities

- `secret-hygiene`: 约束受版本控制的文件不得包含默认或真实凭据；测试与本地脚本使用运行时生成的临时凭据；提交门禁在暂存阶段扫描凭据形态的内容。

### Modified Capabilities

<!-- 无现有 capability 的 requirement 变化 -->

## Impact

- 配置：`agent-service/app/core/config.py`
- 部署：`deploy/docker-compose.yml`、`deploy/wattsentry/docker-compose.yml`、`deploy/.env.example`
- 脚本：`agent-service/scripts/fault_drill.py`、`agent-service/scripts/auth_smoke_test.py`
- 测试：`agent-service/tests/conftest.py`、`agent-service/tests/test_auth_fake.py`、`agent-service/tests/test_email_service.py`、`frontend/e2e/*.spec.ts`
- 门禁与依赖：`.githooks/pre-commit`、`agent-service/pyproject.toml`、`.secrets.baseline`
- 文档：`README.md`、`CLAUDE.md`
