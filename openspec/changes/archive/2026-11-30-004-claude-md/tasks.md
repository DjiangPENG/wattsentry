# Tasks

## 1. 编写 CLAUDE.md

- [x] 1.1 创建仓库根 `CLAUDE.md`，包含四块：项目概览（技术栈、目录职责、最短启动顺序）、常用命令（Postgres/Milvus Compose、后端、前端、pytest、健康检查）、代码约定（`-X utf8`、端口 8300/5173、配置从 `.env` 读取）、禁区（`.env`、`deploy/milvus/user.yaml`、`data/raw/kb/` 不提交；`wattsentry_docs` 不重灌），验证：四个二级标题存在，命令含明确工作目录，端口、集合名与禁区三项均出现
- [x] 1.2 检查文档不含敏感值且足够精炼，验证：`grep -nE 'wattsentry123|rano123|sk-[A-Za-z0-9]' CLAUDE.md` 无输出；文档只列 `.env` 变量名，不含真实密钥；总行数不超过 150 行

## 2. 验证文档中的命令

- [x] 2.1 校验基础设施与前端命令，验证：`docker compose -f deploy/wattsentry/docker-compose.yml config -q` 与 `docker compose -f deploy/docker-compose.yml config -q` 均退出 0；`cd frontend && npm run` 能看到 `dev` 与 `build`；文档中的健康检查 URL 为 `http://127.0.0.1:8300/health`
- [x] 2.2 校验测试命令，验证：`cd agent-service && .venv/bin/python -X utf8 -m pytest -q` 输出 `77 passed`
- [x] 2.3 按文档命令后台启动后端并验证健康检查，验证：`curl -fsS http://127.0.0.1:8300/health` 返回 `{"status":"ok"}`；验证完成后停止后端进程，并确认 8300 端口释放
- [x] 2.4 按文档命令后台启动前端开发服务器，验证：`curl -fsS http://127.0.0.1:5173/` 返回 HTML；验证完成后停止 Vite 进程组，并确认 5173 端口释放（用户同意：5173 被历史进程占用，改用 5187 验证，返回 200 且端口已释放）

## 3. 收尾

- [x] 3.1 检查工作区改动范围，验证：`git status --short` 中本次新增文件仅 `CLAUDE.md`（其他变更应仅为历史 change 的归档/基线/eval 文件），`agent-service/app/`、`frontend/src/`、`pyproject.toml`、Compose 与 `.gitignore` 均无改动
- [x] 3.2 运行 `openspec validate 004-claude-md --strict`，验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 是否把 `CLAUDE.md` 提交进 git 由用户单独确认。
