# Proposal

## Why

wattsentry 目前没有自己的 git 仓库：最近的父级仓库是 `/home/deploy/projects` 下的旧 rano 仓库，只跟踪 `rano/`，wattsentry 的全部代码、测试、部署配置都不在版本控制中。测试基线刚刚建立（77 passed），正是把当前可运行状态冻结为可追溯、可回滚、可推送 GitHub 的 `baseline-v1` 的时机。

## What Changes

- 在 `/home/deploy/projects/wattsentry` 初始化独立 git 仓库（分支 `main`），不触碰父级 rano 仓库。
- 新增仓库根 `.gitignore`，排除：
  - 本地配置与密钥：`.env`、`deploy/milvus/user.yaml`；
  - 知识库原始文件：`**/data/raw/kb/`（匹配 `agent-service/data/raw/kb/`）；
  - 依赖与虚拟环境：`.venv/`、`node_modules/`、`node_modules.*/`；
  - 缓存与构建产物：`__pycache__/`、`*.py[cod]`、`.pytest_cache/`、`.ruff_cache/`、`frontend/dist/`、`*.tsbuildinfo`、`*.bak.*`、`*pycharm-support-libs/`；
  - 日志：`logs/`、`*.log`；
  - IDE 本地配置：`.idea/`、`*.iml`。
- 首次提交所有未被忽略的文件，提交后打 annotated tag `baseline-v1`。
- 配置 `origin` 为 `https://github.com/DjiangPENG/wattsentry.git`，但**不推送**；推送是对外可见操作，留待用户单独确认。
- 不修改任何业务代码、测试、`pyproject.toml` 或部署脚本；`.gitignore` 是本变更唯一新增的受控文件，其余变化只是已有文件首次纳入版本控制。

## Capabilities

### New Capabilities

无。本变更只做仓库冻结与忽略规则，不改变系统可观测行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 新增仓库元数据 `/home/deploy/projects/wattsentry/.git/`、根 `.gitignore`，以及首次提交和 `baseline-v1` tag。
- 纳入版本控制：`agent-service/`、`frontend/`（不含依赖与构建产物）、`deploy/`、`openspec/`、`README.md`、`.claude/`、`rano-mindmaps/`。
- `deploy/tls/.gitignore` 已排除证书与私钥（`*.key`、`*.crt` 等），本次保持不变。
- 不推送远端；不修改父级 `/home/deploy/projects` 仓库。

## 假设

- 仓库根取 `wattsentry/`，而不是已存在且只跟踪 `rano/` 的父级仓库。
- 用户列出的忽略项之外，把 IDE 支持库、构建产物和备份文件也视为「缓存」一并忽略，避免把约 260MB 非源码内容写入基线。
- 使用 annotated tag，便于 `git tag -n` 显示说明。
