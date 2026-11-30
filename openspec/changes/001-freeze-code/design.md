# Design

## Context

见 `proposal.md` 的 Why。影响实施方式的现状：

- `/home/deploy/projects` 已是一个 git 仓库，但只跟踪 `rano/`，远端是 `https://gitee.com/DTQPENG/rano.git`；`wattsentry/` 在其中完全未被跟踪。
- `wattsentry/` 目前没有 `.git`，因此从其内部执行 `git rev-parse --show-toplevel` 会向上解析到 `/home/deploy/projects`；`git init` 后才会解析到自身。
- 全局 git 身份已配置：`jpeng <2470862058@qq.com>`；`init.defaultBranch` 未配置。
- 主要体积：`agent-service/.venv` 7.6G、`frontend/node_modules` 248M、`frontend/node_modules.win-broken` 230M、`agent-service/data/raw/kb` 84M（33 个文件）、两个 PyCharm 支持库目录约 30M、根 `.idea` 7.6M、`frontend/dist` 792K。
- `deploy/tls/.gitignore` 已排除 `*.key`、`*.crt`、`*.csr`、`*.srl`；`agent-service/.env.example`、`frontend/.env.example` 需要保留在仓库中。
- 测试基线为 `agent-service` 下 77 passed。

## Goals / Non-Goals

**Goals:**

- 在 `wattsentry/` 建立独立仓库，首次提交只包含源码、配置模板、部署定义与文档。
- 用可审查的 `.gitignore` 保证 `.env`、`deploy/milvus/user.yaml`、`data/raw/kb/`、依赖目录、缓存、日志不进入版本控制。
- 在唯一一次初始提交上创建 annotated tag `baseline-v1`。
- 提交前用命令验证忽略规则与暂存清单，而不是只依赖肉眼检查。

**Non-Goals:**

- 不推送、不 fetch、不把远端历史合并进来；远端操作留待用户确认。
- 不引入 Git LFS、submodule 或历史迁移。
- 不修改业务代码、测试、依赖清单或部署脚本。
- 不配置 CI/CD。

## Decisions

1. **仓库根取 `wattsentry/`，独立 `git init`。**
   备选是继续使用父级仓库，但它只跟踪 `rano/`、远端也是 rano，会把两个项目的历史和远端混在一起，因此拒绝。

2. **显式执行 `git init -b main`。**
   因为 `init.defaultBranch` 为空，显式指定避免落成 `master`；`main` 与 GitHub 默认分支一致。备选：沿用父仓库的 `master`，但对新远端没有收益。

3. **`.gitignore` 区分「无内部斜杠」与「含内部斜杠」两类模式。**
   实施时验证发现：含内部斜杠的模式会被锚定到 `.gitignore` 所在目录，因此 `data/raw/kb/` 匹配不到 `agent-service/data/raw/kb/`。改用 `**/data/raw/kb/` 跨层级匹配；`.env`、`.venv/`、`logs/` 这类无内部斜杠的模式本身就会在任意层级命中。`.env` 精确匹配文件名，不会误伤 `.env.example`。备选：写死 `agent-service/...` 前缀或使用 `.env*` 加否定规则，前者不通用，后者容易把模板文件一起忽略。

4. **除用户列出的路径外，忽略 IDE、构建与备份产物。**
   包括 `.idea/`、`*.iml`、`*pycharm-support-libs/`、`frontend/dist/`、`*.tsbuildinfo`、`*.bak.*`、`node_modules.*/`。理由是这些是本地生成或可再生的约 260MB 内容；文件仍留在磁盘，只是不进基线。备选：严格只忽略用户列出的项，但会把 `node_modules.win-broken`（230M）等写入仓库。

5. **打 annotated tag。**
   `git tag -a baseline-v1 -m "..."` 能让 `git tag -n` 显示说明，也便于将来追溯冻结原因。备选：轻量 tag，`git tag -n` 只能显示提交标题。

6. **配置 `origin` 但不推送。**
   远端地址使用用户提供的 `https://github.com/DjiangPENG/wattsentry.git`。推送会改变外部共享状态，且远端可能已有内容，因此明确留到用户确认后执行。

7. **提交前设置安全闸门。**
   依次验证：`git check-ignore -v` 对敏感路径生效、对 `.env.example` 不生效；`git add -A` 后检查 `git ls-files` 不含 `.env`、`user.yaml`、`data/raw/kb`、`node_modules`、`.venv`、`*.key`；确认无误后再 commit。备选：直接 `git add . && commit`，但一旦把密钥写入首提交，清理历史代价很高。

8. **测试在提交前运行。**
   验收要求 77 passed；若当前不绿，先停下来排查，不把失败状态冻结进基线。

## Risks / Trade-offs

- [忽略规则漏项导致密钥或 84M 知识库进入首次提交] → `check-ignore` + 暂存清单双重校验；发现后删除 `.git` 重来或 `git rm --cached` 后再提交，绝不带病提交。
- [`node_modules.win-broken` 等非标准目录名漏网] → 明确写 `node_modules.*/`，并在 `git ls-files` 中检查任何包含 `node_modules` 的路径。
- [远端已存在提交，将来 push 被拒] → 本次不推送；在后续推送步骤先 `git fetch` 比较，必要时与用户确认合并策略。
- [在父仓库内部嵌套新仓库造成困惑] → 父仓库只跟踪 `rano/`，不修改其配置；文档中明确仓库根为 `wattsentry/`。
- [tag 打错提交] → 先 commit 再 tag，并用 `git tag -n`、`git log --oneline --decorate -1` 复核。
- [IDE/构建产物被忽略后，他人无法复现本地环境] → 这些都是可再生成内容；依赖通过 `pyproject.toml`、`package-lock.json` 重建。

## Migration Plan

- 本变更只新增本地仓库元数据与根 `.gitignore`，无数据迁移。
- 回滚：删除 `wattsentry/.git` 与根 `.gitignore` 即可恢复到无版本控制状态；未推送前不影响任何人。
- 后续（需用户确认）：`git fetch origin` 检查远端状态，再执行 `git push -u origin main --tags`。

## Open Questions

无。
