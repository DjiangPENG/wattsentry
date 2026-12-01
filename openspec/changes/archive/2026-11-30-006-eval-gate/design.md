# Design

## Context

见 `proposal.md` 的 Why。影响实施的现状（已核实）：

- 仓库没有 `.githooks/`、根 `scripts/`、`.claude/settings.json`、`.claude/hooks/`；`core.hooksPath` 未设置。
- `agent-service/eval/baseline.json` 的汇总为 `total=40, answerable=32, refusal=8, hit=32`；`eval/run_baseline.py` 的 `DEFAULT_K=5`，支持 `--output`；`eval/last_run.json` 目前不存在。
- `agent-service` 的 pytest 当前为 77 passed，单次约 2–3 秒；40 题检索评测需要加载 embedding 并调用 Milvus + reranker，耗时明显更长。
- 仓库有许多历史未提交变更；验证 hook 时不能通过真实 commit 产生额外历史，需用暂存临时文件 + 直接执行 hook 的方式。
- 用户指定的可改文件仅：`CLAUDE.md`、`eval/compare.py`、`.githooks/pre-commit`、`scripts/setup_hooks.sh`、`.claude/settings.json`、`.claude/hooks/guard_git.py`。

## Goals / Non-Goals

**Goals:**

- 任何提交先过 pytest；命中 `app/rag/`、`app/core/`、`eval/` 时再跑 40 题评测，hit@5 低于基线即拒绝。
- 用最短路径完成「样式文件提交」：只跑 pytest，不加载 embedding、不跑评测。
- 用 Claude Code 的 PreToolUse hook 拦住 `--no-verify` / `-n`，并给出正常提交的替代做法。
- 所有失败都有可读提示，不向用户吐 Python 堆栈。

**Non-Goals:**

- 不修改业务代码、检索实现、`baseline.json`、`questions.json` 或测试。
- 不改 `.gitignore`；`eval/last_run.json` 作为工作产物保留未跟踪状态。
- 不做 CI 服务端门禁；本次是本地 git hook 与 Claude Code hook。
- 不覆盖用户已有的 `.claude/settings.json` 配置。

## Decisions

1. **pre-commit 顺序固定为：venv 检查 → pytest → 路径过滤 → 评测 → compare。**
   先做最便宜且所有提交都必须过的 pytest；只有命中检索/评测路径才付出评测成本。备选：先判断路径再 pytest，但会让测试门禁绕过条件变复杂。

2. **路径过滤使用 `git diff --cached --name-only` 并按前缀匹配。**
   正则同时接受 `agent-service/app/rag/...` 与裸 `app/rag/...`，覆盖从根或子目录暂存的情况；命中 `app/rag/`、`app/core/`、`eval/` 任一即触发。备选：`git status` 判断工作区，会受未暂存改动干扰。

3. **pre-commit 与 setup 都检查 `.venv/bin/python`，失败时只打印两行提示。**
   提示内容为「未找到 agent-service/.venv/bin/python」和「请先 cd agent-service && uv sync」；pre-commit 直接 exit 1，不执行 pytest/评测，避免堆栈。setup 仍然设置 hooksPath，然后提示。

4. **评测命令为 `run_baseline.py --output eval/last_run.json`，compare 读取默认路径。**
   不改 `run_baseline.py`；它已支持 `--output`，能覆盖 `last_run.json`。compare 支持 `--baseline/--current` 参数是为了单元自测，门禁使用默认值。

5. **compare 的判定只看 32 道可答题的 hit 计数。**
   条件：`len(results) >= 40`、当前 answerable 数为 32、当前 hit 数不低于基线 hit 数。失败时打印基线/本次命中数与「掉下来的题」（基线 hit=true 且本次 hit=false 的 id）。拒答题不参与判定；`baseline.json` 只读，compare 不写任何文件。

6. **guard 只分析 PreToolUse 的 stdin JSON，不执行命令。**
   匹配 `tool_name in {Bash, PowerShell}`，命令文本含 `git commit` 或 `git push`，且含 `--no-verify` 或短选项中含 `n` 时，stderr 输出「门禁不能跳过，请正常提交」+「直接运行 git commit / git push，让 pre-commit 执行 pytest 与评测」，exit 2。备选：解析完整 shell 语法，成本高且本场景不需要。

7. **`.claude/settings.json` 采用合并写入。**
   读取已有 JSON（不存在则新建空对象），保留全部既有键；只在 `hooks.PreToolUse` 数组中追加一个 `matcher: "Bash|PowerShell"` 的条目，命令为 `python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/guard_git.py"`。重复执行不产生重复条目。使用系统 `python3` 而不是 `.venv`，保证虚拟环境缺失时 guard 仍可用。

8. **验证不产生真实提交。**
   - 样式路径：在 `frontend/src/` 放一个临时文件并 `git add`，直接执行 `.githooks/pre-commit`，记录耗时并确认输出没有评测段；之后 `git rm --cached` 并删除文件。
   - 检索降级：备份 `eval/run_baseline.py`，把 `DEFAULT_K` 改为 1，暂存一个 `eval/` 下的临时文件，执行 hook，确认 compare 失败并列出掉题；恢复脚本、重新执行 hook 确认通过；清理暂存与临时文件。
   - `.venv` 缺失：在 `/tmp` 建临时 git 仓库，复制 pre-commit 和空的 `agent-service/`，暂存文件后执行 hook，确认只输出提示。
   - guard：用合成 JSON 通过 stdin 调用脚本，检查 exit 2 与 stderr；再验证普通 commit 与无关工具返回 0。
   - 所有验证后校验 `eval/baseline.json` 与 `questions.json` 的 sha256 未变。

9. **CLAUDE.md 只加门禁说明，不改既有四块结构。**
   「常用命令」加 `bash scripts/setup_hooks.sh` 与自动跑 pytest/评测的说明；「禁区」加 `--no-verify` / `-n` 禁令。

10. **已知限制写进文档与风险：评测脚本自行构造检索参数。**
    触发范围包含 `app/rag`，但 `run_baseline.py` 没有调用 `ParentChunkRetriever.retrieve`；只改该方法内部实现时评测结果可能不变。本次不修改该脚本（不在允许文件内），验收的 top-k 降级通过临时改 `DEFAULT_K` 完成。

## Risks / Trade-offs

- [生产 retriever 改动未被评测真实覆盖] → 已记录为已知限制；触发仍会跑评测，能覆盖 `create_cross_encoder_ranker` 与向量检索参数的变化；需要完整覆盖时另开 change 修改 run_baseline。
- [评测依赖 Milvus/embedding/reranker，环境不可用时提交被拒] → pre-commit 打印「评测运行失败」并给出命令；不静默跳过。
- [每次提交都跑 pytest，慢] → pytest 约 2–3 秒；评测只在命中路径时运行。
- [`git push -n` 是 dry-run，却被当成跳过门禁] → 按用户要求统一拦截；在 guard 的提示里建议直接 `git push`。
- [`eval/last_run.json` 成为未跟踪文件] → 明确为工作产物，不改 `.gitignore`；是否纳入版本控制由用户决定。
- [settings hook 需要 Claude Code 重新加载才生效] → 直接调用脚本验证行为；在最终说明中提示可能需要重启会话。
- [hook 写入历史或残留进程] → 验证用临时文件与直接执行，不 commit；清理暂存、临时文件和恢复备份，校验 sha256。

## Migration Plan

- 每个克隆执行一次 `bash scripts/setup_hooks.sh` 设置 `core.hooksPath`。
- 回滚：`git config --unset core.hooksPath`，删除新增的 hook/脚本/settings 文件，恢复 CLAUDE.md 段落。
- 不影响运行中的服务、数据库或 Milvus。

## Open Questions

无。
