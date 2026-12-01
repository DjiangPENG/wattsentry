# Tasks

## 1. 仓库初始化与忽略规则

- [x] 1.1 在 `/home/deploy/projects/wattsentry` 执行 `git init -b main`，验证：`git rev-parse --show-toplevel` 输出 `/home/deploy/projects/wattsentry`，`git branch --show-current` 输出 `main`
- [x] 1.2 新建仓库根 `.gitignore`，包含环境变量与密钥（`.env`、`deploy/milvus/user.yaml`）、知识库原始文件（`**/data/raw/kb/`）、依赖（`.venv/`、`node_modules/`、`node_modules.*/`）、缓存与构建产物（`__pycache__/`、`*.py[cod]`、`.pytest_cache/`、`.ruff_cache/`、`frontend/dist/`、`*.tsbuildinfo`、`*.bak.*`、`*pycharm-support-libs/`）、日志（`logs/`、`*.log`）、IDE（`.idea/`、`*.iml`），验证：`git check-ignore -v` 对 `agent-service/.env`、`deploy/milvus/user.yaml`、`agent-service/data/raw/kb` 下任一文件、`agent-service/.venv`、`frontend/node_modules`、`frontend/node_modules.win-broken`、`agent-service/logs/server.log`、`.idea` 均输出匹配规则，而 `agent-service/.env.example` 与 `frontend/.env.example` 不被忽略（`check-ignore` 返回非零）
- [x] 1.3 添加远端 `git remote add origin https://github.com/DjiangPENG/wattsentry.git`，验证：`git remote -v` 显示 fetch/push 均为该地址；本任务不执行任何 fetch/push

## 2. 首次提交

- [x] 2.1 在 `agent-service/` 运行 `.venv/bin/python -m pytest -q`，确认冻结前测试为 `77 passed`，验证：输出通过数与 [baseline/test-baseline.md](../../../agent-service/baseline/test-baseline.md) 记录的 N 一致；若不为 77，暂停并排查后再继续
- [x] 2.2 在仓库根执行 `git add -A`，验证：`git ls-files` 不含任何 `.env`（`.env.example` 除外）、`user.yaml`、`data/raw/kb/`、`node_modules`、`.venv`、`*.key`；`git ls-files | wc -l` 记录纳入文件数；`git status --short` 展示的待提交内容与预期一致
- [x] 2.3 创建首次提交，提交信息说明这是冻结的代码基线（按仓库要求附带 Co-Authored-By 署名），验证：`git log --oneline -1` 显示该提交，`git status --porcelain` 为空（被忽略文件除外）
- [x] 2.4 检查仓库体积，验证：`du -sh .git` 明显小于 `.venv`（7.6G）、`node_modules`（248M）与 `data/raw/kb`（84M），应低于 100MB；`git ls-files` 中不含依赖、知识库或虚拟环境路径

## 3. 打基线标签

- [x] 3.1 创建 annotated tag：`git tag -a baseline-v1 -m "冻结代码基线：77 passed 的 wattsentry 初始提交"`，验证：`git tag -n` 显示 `baseline-v1` 及说明，`git rev-list -n1 baseline-v1` 等于 `git rev-parse HEAD`

## 4. 验收

- [x] 4.1 验证敏感文件未入库：`git ls-files | grep -E '(^|/)(\.env$|user\.yaml$|data/raw/kb/|.*\.key$)'` 无输出，同时 `git ls-files | grep -E '\.env\.example$'` 能看到两个模板文件，验证：两条命令的实际输出符合预期
- [x] 4.2 验证仓库状态与远端配置：`git status --porcelain` 为空、`git remote get-url origin` 为指定 GitHub 地址、`git rev-parse --abbrev-ref '@{upstream}'` 失败（证明确实未推送），验证：命令输出与上述一致
- [x] 4.3 在 `agent-service/` 重新运行 `.venv/bin/python -m pytest -q`，验证：仍为 `77 passed`

## 5. 收尾校验

- [x] 5.1 运行 `openspec validate 001-freeze-code --strict`，并确认除根 `.gitignore` 与 `.git/` 外没有业务文件被修改（`git status` 干净、`git diff HEAD --stat` 为空），验证：校验通过、工作区无未提交改动

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 推送远端需要用户单独确认；确认后先 `git fetch origin` 检查远端是否已有提交，再执行 `git push -u origin main --tags`。
