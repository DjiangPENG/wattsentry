# Tasks

## 1. 扫描门禁基础

- [x] 1.1 在 `agent-service/pyproject.toml` 的 dev 依赖中加入 `detect-secrets`（限定主版本），执行 `cd agent-service && uv sync`，确认 `.venv/bin/detect-secrets --version` 可运行
- [x] 1.2 生成初始 `.secrets.baseline` 并写入仓库根目录，执行 `agent-service/.venv/bin/detect-secrets scan --baseline .secrets.baseline` 确认命令可复现当前结果
- [x] 1.3 在 `.githooks/pre-commit` 的 pytest 之后增加暂存文件扫描；扫描器缺失时失败关闭并提示 `uv sync`，无暂存文件时跳过
- [x] 1.4 暂存一个含假凭据的临时文件，确认钩子拒绝提交并输出文件与行号；删除临时文件后确认放行

## 2. 默认口令与部署配置

- [x] 2.1 移除 `DatabaseSettings.password` 的默认值；在未设置 `DB_PASSWORD` 的进程中导入配置应报缺失错误，执行 `pytest -q` 确认测试仍全绿
- [x] 2.2 将 `deploy/docker-compose.yml` 与 `deploy/wattsentry/docker-compose.yml` 的 Postgres、MinIO 口令改为必填插值；用缺少变量的临时环境执行 `docker compose config` 应报错，补齐后应通过
- [x] 2.3 在 `deploy/.env.example` 补 `MINIO_ROOT_USER`、`MINIO_ROOT_PASSWORD`；在 `README.md` 与 `CLAUDE.md` 的启动步骤加入复制 `deploy/.env.example` 为 `deploy/.env` 的说明，并注明部署口令需与 `agent-service/.env` 一致
- [x] 2.4 执行 `git check-ignore -v deploy/.env` 确认该文件仍被忽略，`git status --short` 中不出现任何 `.env`

## 3. 脚本临时口令

- [x] 3.1 将 `scripts/fault_drill.py` 的固定口令改为 `secrets.token_urlsafe(16)` 运行时生成；用两个独立进程执行 `runpy.run_path` 读取 `PASSWORD`，确认两次结果不同
- [x] 3.2 将 `scripts/auth_smoke_test.py` 的固定口令与 `wrong-password` 改为同一随机口令及其派生值；确认错误口令不等于正确口令，且两个独立进程生成不同口令
- [x] 3.3 执行 `git grep` 检查旧口令字面量（`fault-drill-pass-123`、`test-pass-123`、`wrong-password`）不再出现在脚本中

## 4. 测试与 E2E 假值

- [x] 4.1 在 `tests/conftest.py` 导入配置前用 `secrets` 生成 `JWT_SECRET`（≥32 字符）、API key、token 与数据库口令；执行 `pytest -q` 确认隔离与断言不受影响
- [x] 4.2 将 `tests/test_email_service.py` 的 token 改为运行时生成，断言改为引用消息对象中的值；执行该文件的测试确认通过
- [x] 4.3 将 `tests/test_auth_fake.py` 的 `CSRF_TOKEN` 改为运行时生成；执行该文件的测试确认通过
- [x] 4.4 将 `frontend/e2e/` 中的 `test-csrf` mock 值改为 `crypto.randomUUID()`；运行受影响的 E2E 用例（error、interrupt、composer、prompt-suggestion、todo-list）确认通过
- [x] 4.5 运行 `agent-service/.venv/bin/detect-secrets scan` 检查剩余命中；对无法生成且确属假值的孤立项（如 `test_rag_fusion.py` 中的 `api_key` 短假值）使用行内 `pragma: allowlist secret` 并写明理由

## 5. 基线收敛与集成验证

- [x] 5.1 重新生成 `.secrets.baseline`，确认不存在应用源码或部署配置的整目录排除，剩余条目仅为已复核的孤立假值
- [x] 5.2 执行 `pytest -q` 确认全部通过，执行 `openspec validate 030-secret-hygiene --strict` 确认规范校验通过
- [x] 5.3 用临时 `deploy/.env` 执行 `docker compose -f deploy/wattsentry/docker-compose.yml config` 与 `docker compose -f deploy/docker-compose.yml config`，确认变量替换正确且未回退默认口令
- [x] 5.4 执行 `git status --short` 复核提交范围，确认不含 `.env`、`user.yaml`、`data/raw/kb/` 或本地生成文件

## Workflow follow-up

- 评审通过后运行 `/opsx:archive` 归档本 change。
