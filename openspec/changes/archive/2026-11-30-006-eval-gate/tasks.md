# Tasks

## 1. CLAUDE.md 门禁说明

- [x] 1.1 在 `CLAUDE.md`「常用命令」增加 `bash scripts/setup_hooks.sh` 与「提交自动跑 pytest；改到 `agent-service/app/rag/`、`app/core/` 或 `eval/` 时自动跑 40 题评测」说明，在「禁区」增加「不许用 `--no-verify` / `-n` 跳过门禁」，验证：`grep` 能命中 `setup_hooks.sh`、`40 题`、`--no-verify`，四块标题仍完整

## 2. 评测比较器

- [x] 2.1 新增 `agent-service/eval/compare.py`：默认读取 `eval/baseline.json` 与 `eval/last_run.json`，只统计 `type=answerable` 的 hit；结果不足 40、可答题不是 32、或 hit 数低于基线时 exit 1，并打印基线/本次命中数和「掉下来的题」，验证：用 `/tmp` 临时夹具测试「相同结果 exit 0」「少 1 个 hit exit 1 且列出题号」「results 39 条 exit 1」
- [x] 2.2 验证基线只读，验证：运行 compare 前后 `sha256sum eval/baseline.json` 与 `eval/questions.json` 不变；compare 的源码中不出现写入这两个路径的代码

## 3. Git hooks 与安装脚本

- [x] 3.1 新增 `.githooks/pre-commit`：检查 `.venv/bin/python`（缺失时两行提示并 exit 1）→ 进入 `agent-service` 跑 `-X utf8 -m pytest -q` → 用 `git diff --cached --name-only` 匹配 `app/rag/`、`app/core/`、`eval/` → 命中则 `run_baseline.py --output eval/last_run.json` 并执行 `compare.py`，验证：`bash -n .githooks/pre-commit` 通过，`chmod +x` 后文件可执行
- [x] 3.2 新增 `scripts/setup_hooks.sh`：执行 `git config core.hooksPath .githooks` 并打印当前值；`.venv` 缺失时提示 `cd agent-service && uv sync`，验证：在真实仓库执行后 `git config --get core.hooksPath` 输出 `.githooks`；在 `/tmp` 临时仓库复制脚本并去掉 `.venv`，执行后能看到提示
- [x] 3.3 验证快路径：暂存一个临时的 `frontend/src/__eval_gate_probe.css`，直接执行 `.githooks/pre-commit`，验证：只出现 pytest 段、没有「运行 40 题评测」、耗时在秒级；随后取消暂存并删除临时文件
- [x] 3.4 验证评测拦截：备份 `eval/run_baseline.py`，把 `DEFAULT_K` 从 5 改为 1，暂存一个 `agent-service/eval/` 下的临时文件，执行 hook，验证：compare 失败并列出掉下来的题、打印基线与本次 hit@5；恢复脚本后再次执行 hook，验证：pytest 与评测均通过；清理暂存与临时文件并校验 `run_baseline.py` sha256 恢复原值
- [x] 3.5 验证 `.venv` 缺失时的提交提示：在 `/tmp` 建临时 git 仓库，复制 `.githooks/pre-commit`，创建空的 `agent-service/` 并暂存一个文件，执行 hook，验证：输出「请先创建虚拟环境」类提示、退出码非 0、没有 Python Traceback

## 4. Claude Code guard

- [x] 4.1 新增 `.claude/hooks/guard_git.py`：读取 stdin JSON，匹配 `Bash|PowerShell`；命令含 `git commit`/`git push` 且带 `--no-verify` 或短选项含 `n` 时向 stderr 输出「门禁不能跳过，请正常提交」和正常提交的替代做法，exit 2，验证：合成输入测试 `commit --no-verify`、`push --no-verify`、`commit -n` 均 exit 2；普通 `git commit`、`ls`、非 Bash 工具均 exit 0
- [x] 4.2 创建或合并 `.claude/settings.json`：保留既有键，只向 `hooks.PreToolUse` 追加 `matcher: "Bash|PowerShell"` 且命令为 `python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/guard_git.py"`，验证：JSON 可解析、matcher 存在；重复执行合并逻辑不产生重复条目
- [x] 4.3 验证 settings 中的命令可执行，验证：用合成 PreToolUse JSON 执行 `python3 .claude/hooks/guard_git.py` 得到 exit 2 与提示；在最终说明中注明 Claude Code 可能需要重载设置后才会对新工具调用生效

## 5. 收尾

- [x] 5.1 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`，验证：`77 passed`；并检查 `git status --short` 本次变更仅限 `CLAUDE.md`、`agent-service/eval/compare.py`、`.githooks/pre-commit`、`scripts/setup_hooks.sh`、`.claude/settings.json`、`.claude/hooks/guard_git.py`（其他为历史未提交文件），业务代码、`baseline.json`、`questions.json` 未改
- [x] 5.2 运行 `openspec validate 006-eval-gate --strict`，验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 是否提交这些门禁文件、是否让 `eval/last_run.json` 进入版本控制，由用户单独确认。
