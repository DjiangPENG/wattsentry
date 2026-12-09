# Design

## Context

- `Settings` 在导入时实例化；`DatabaseSettings.password` 目前带默认值，未配置 `DB_PASSWORD` 时仍可连接。
- `deploy/docker-compose.yml` 与 `deploy/wattsentry/docker-compose.yml` 为 Postgres、MinIO 口令提供默认值；`deploy/.env.example` 只列了 Postgres 变量。
- 演练与冒烟脚本使用固定测试口令；`tests/conftest.py` 在导入应用前注入固定假环境变量；部分测试与 E2E 断言依赖固定假 token。
- `.githooks/pre-commit` 目前只运行 pytest，并只在检索/核心/评测改动时运行评测，没有凭据扫描。

## Goals / Non-Goals

**Goals:**

- 配置缺失时失败关闭，不静默使用已知口令。
- 受版本控制的测试与脚本中不出现凭据形态的固定字面量。
- 暂存阶段即可拦截新引入的默认口令、真实密钥和凭据形状内容。
- 基线随仓库提交，只保留已复核的假值。

**Non-Goals:**

- 不改写 git 历史，不轮换凭据；本次未发现真实凭据泄漏。
- 不引入外部密钥管理服务，也不改变运行时凭据的来源（仍为环境变量或 `.env`）。
- 不扫描未入库的 `.env`、运行时环境变量或容器内文件。
- 不改变邮件 token 的存储、哈希或日志脱敏行为。

## Decisions

### 1. `DB_PASSWORD` 设为必填

移除 `DatabaseSettings.password` 的默认值。测试通过 `conftest.py` 注入，本地通过 `agent-service/.env` 提供，compose 后端通过 `env_file` 提供，因此现有流程不需要新增来源；缺配置时在导入阶段直接报错，比运行期连接失败更早暴露。

替代方案是保留默认值并加“仅开发”标记，但应用无法可靠判断部署环境，仍会静默生效，故不采用。

### 2. compose 口令改为必填插值

两个 compose 文件的 Postgres、MinIO 口令改为 `${VAR:?<提示>}`，缺少变量时 compose 在解析阶段失败。`deploy/.env.example` 补 `MINIO_ROOT_USER`、`MINIO_ROOT_PASSWORD`；README 与 CLAUDE.md 的启动步骤增加复制 `deploy/.env.example` 为 `deploy/.env` 的说明。

替代方案是保留默认值并在启动脚本里覆盖，但这会把默认口令留在受版本控制的文件中，与目标冲突。代价是首次启动多一步复制环境文件。

### 3. 临时凭据在运行时生成

- Python 脚本用 `secrets.token_urlsafe(16)` 生成每次运行的口令；错误口令由同一随机值加后缀派生，避免与正确口令重合。
- `conftest.py` 在写入 `os.environ` 前生成 `JWT_SECRET`（≥32 字符）、API key、token 与数据库口令；同一测试进程内保持稳定。
- 测试夹具用 `uuid4().hex` 或 `secrets.token_urlsafe` 生成 token；断言先接收消息对象，再引用其字段，避免比较固定字面量。
- E2E 的 CSRF mock 值改用 `crypto.randomUUID()`；它只用于 mock，不参与真实校验。

替代方案是把假值集中到一个常量模块，但仍会在源码中留下固定字面量，扫描器仍会命中，故不采用。脚本不提供环境变量覆盖，因为演练与冒烟不需要跨进程复用同一口令。

### 4. 提交门禁使用 detect-secrets

`detect-secrets` 加入 `agent-service` 的 dev 依赖，随 `uv sync` 安装。钩子在 pytest 之后执行：

```bash
git diff --cached --name-only --diff-filter=ACM -z \
  | xargs -0 -r agent-service/.venv/bin/detect-secrets-hook \
      --baseline .secrets.baseline
```

- 无暂存文件时不执行扫描。
- 扫描器不存在时直接失败并提示 `uv sync`，不静默跳过。
- 基线在清理完成后生成；确需保留的孤立假值使用行内 `pragma: allowlist secret` 并写明原因，不用整目录排除。
- 不采用 gitleaks：它是外部二进制，缺失时门禁会失效；也不自写正则，漏报与维护成本更高。

### 5. 验证方式

- `pytest -q` 保持全绿，确认必填配置与运行时假值没有破坏测试隔离。
- 逐个暂存一个含假凭据的临时文件，确认钩子拒绝；移除后确认放行。
- 用临时环境文件执行 `docker compose config`，确认缺少变量时报错、补齐后通过。
- 重新生成 `.secrets.baseline`，确认为空或只含行内白名单项。

## Risks / Trade-offs

- [compose 必填变量增加首次启动步骤] → 在错误信息与 README/CLAUDE.md 中给出复制 `deploy/.env.example` 的命令，并说明部署口令需与 `agent-service/.env` 一致。
- [detect-secrets 版本升级会改变检测结果] → 在 dev 依赖中限定主版本，基线随版本变更显式重新生成，不自动改写。
- [随机口令降低失败现场的可复现性] → 脚本只输出账号名与结果，不输出口令；账号本身带时间戳后缀，足以定位单次运行。
- [基线可能被用来掩盖真实命中] → 只接受孤立行内白名单，并要求写明理由；任务中包含逐条复核基线。
- [必填 `DB_PASSWORD` 会让直接导入配置的临时命令失败] → 文档说明所有后端命令在 `agent-service` 下执行并使用现有 `.env`；测试已注入假值。

## Migration Plan

1. 增加 detect-secrets 依赖、钩子与初始基线，先记录现状。
2. 移除应用与 compose 的默认口令，补环境变量示例与启动文档。
3. 脚本与测试改为运行时生成，修正依赖固定值的断言。
4. 重新生成基线至空（或仅行内白名单），验证钩子对违规内容失败关闭。
5. 运行 pytest 与相关 E2E，确认行为不变。

回滚时整体还原本次提交即可；没有数据库结构或数据迁移，compose 变量与配置必填项均可随代码回退。
