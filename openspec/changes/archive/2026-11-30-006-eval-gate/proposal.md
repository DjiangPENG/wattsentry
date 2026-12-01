# Proposal

## Why

检索评测目前只能手动运行，改完 `app/rag`、`app/core` 或 `eval/` 后没人保证 hit@5 不下降；即使有 pre-commit，也可以用 `--no-verify` 轻易绕过。把「先过 pytest、再对检索改动跑 40 题评测」做成默认关卡，并拦住跳过门禁的提交动作，回归才有约束力。

## What Changes

- `CLAUDE.md`：
  - 「常用命令」增加提交门禁说明与 `bash scripts/setup_hooks.sh`；
  - 「禁区」增加「不许用 `--no-verify` / `-n` 跳过门禁」。
- 新增 `agent-service/eval/compare.py`：读取 `eval/baseline.json` 与 `eval/last_run.json`，只比较 32 道可答题的 hit@5；低于基线或结果不足 40 条时 exit 1，打印掉下来的题号、基线与本次命中数。`last_run.json` 每次覆盖，`baseline.json` 只读。
- 新增 `.githooks/pre-commit`：
  1. 先进入 `agent-service` 跑 `pytest -q`，不通过直接拒绝；
  2. 用 `git diff --cached --name-only` 判断是否命中 `app/rag/`、`app/core/`、`eval/`；
  3. 命中则运行 40 题评测生成 `eval/last_run.json`，再调用 `compare.py`；否则直接放行。
- 新增 `scripts/setup_hooks.sh`：设置 `core.hooksPath=.githooks` 并打印当前值；`.venv` 缺失时给出「先建虚拟环境」的可读提示。
- 新增 `.claude/hooks/guard_git.py`：PreToolUse 匹配 `Bash|PowerShell`，命中 `git commit`/`git push` 且带 `--no-verify` 或 `-n` 时向 stderr 输出「门禁不能跳过，请正常提交」和替代做法，exit 2。
- 新增/合并 `.claude/settings.json` 的 `hooks.PreToolUse` 段，注册上述 guard；保留已有配置，不覆盖。
- 不修改业务代码、`eval/baseline.json`、`eval/questions.json`、`pyproject.toml` 或 `.gitignore`。

## Capabilities

### New Capabilities

无。本变更只加提交门禁与本地 hook，不改变系统运行行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 新增：`eval/compare.py`、`.githooks/pre-commit`、`scripts/setup_hooks.sh`、`.claude/hooks/guard_git.py`、`.claude/settings.json`；修改：`CLAUDE.md`。
- 本地 git 配置：`core.hooksPath=.githooks`（由 setup 脚本设置）。
- 每次提交会跑 77 个 pytest；命中检索/评测路径时额外跑 40 题检索（约数十秒）并写 `eval/last_run.json`。
- 不写数据库、不改 Milvus 集合、不重建向量、不改基线文件。

## 验收口径

- 执行 `bash scripts/setup_hooks.sh` 后，`git config --get core.hooksPath` 输出 `.githooks`。
- 只改样式文件提交：只跑 pytest，不触发评测，秒级通过。
- 把评测检索的 top-k 从 5 改成 1 后提交：被拒，输出列出掉下来的题与 hit@5 对比；恢复后通过。
- 在 Claude Code 中用 `--no-verify` 提交：被 guard 拦截，看到正常提交的替代做法。
- `.venv` 缺失时触发提交：输出可读提示，不吐堆栈。

## 假设

- 验收里的「retriever 的 top_k」按评测脚本的检索 top-k 执行：临时把 `eval/run_baseline.py` 的 `DEFAULT_K` 从 5 改为 1，验证后恢复；不永久修改业务代码。
- 门禁的评测只比较 32 道可答题的 hit 计数；8 道拒答题不参与通过/失败判定。
- `eval/last_run.json` 是每次评测覆盖的工作产物，不纳入基线；本次不改 `.gitignore`。
- `core.hooksPath` 是本地配置，新克隆需要重新执行 setup 脚本。
- 已知限制：`eval/run_baseline.py` 自行构造检索参数，没有调用 `ParentChunkRetriever.retrieve`。本次不修改该脚本，因此只改 `retrieve` 内部实现而评测未经过它时，结果可能不变；触发范围仍按用户要求包含 `app/rag`、`app/core`、`eval/`。
