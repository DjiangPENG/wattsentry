# WattSentry 验收记录

日期：2026-11-25

## 环境

- 新库：`wattsentry` @ `127.0.0.1:5433`，容器 `wattsentry-postgres` healthy
- 旧库：`rano` @ `127.0.0.1:5432`，容器 `rano-postgres` healthy，未修改
- 向量集合：`wattsentry_docs`（124 条），旧集合 `rano_docs_hf`（748 条，未修改）
- Embedding：本机 4GB 显存加载 Qwen3-Embedding OOM，当前使用 `RAG_EMBEDDING_DEVICE=cpu`

## 已通过

- 数据库与种子：六张业务表，四类 active 文档 4/3/4/3，演示用户 `id=1`
- 实例隔离：新库 14 份文档、0 个会话；旧库 19 份文档、10 个会话
- Checkpoint：新库自动创建 4 张 checkpoint 表，旧库未新增
- 命名重构：`save_ops_plan`、`ops_plans`、`ops_plan_items` 生效，后端可启动
- 前端构建：`npm run build` 通过，四个文档类型标签与三个建议问题已进入产物
- 入库：14 份文档均产生父块（6~13 个/文档）与子块
- 检索：三组样例问题均命中正确章节
  - PCS 过温降额 → 故障处理指导书 / E-021 / 排查顺序
  - 电池簇压差 → 巡检指导书 / 月度巡检 / 压差检查
  - 并网功率因数 → 并网处置指南 / 调度考核 / 功率因数考核
- 画像追问：仅询问设备画像，未直接给处置结论
- 检索引用：使用 5 个来源，全部来自本次 `additional_info`，无编造编号
- 安全边界：拒绝操作票与带电进入电池舱，先给停机、隔离、疏散提示，无编造引用
- 方案链路：生成 6 项方案 → interrupt → 确认 → 落库；优先级 1~6，doc_id 与文档名一致
- 前端确认弹窗：`api.ts` 解析 `interrupt`，`AdvisorPage` 展示方案项并通过 `/chat` 的 `decision` 恢复；`npm run build` 通过，产物包含确认弹窗
- 前端 dev server：`http://127.0.0.1:5173` 可访问，标题为 WattSentry，`/api` 代理返回 14 份文档
- 回滚：旧 `.env` 启动后原 Rano 文档 19、会话 10 正常；切回后 WattSentry 文档 14、方案 1 仍在
- 根目录迁移：`rano/` → `wattsentry/` 完成，venv shebang、Jupyter 脚本、IDE 引用已同步；后端 8300、前端 5173、Jupyter 8888 均从新路径运行
- 浏览器端方案确认：用户已在真实浏览器中完成“生成方案 → 确认弹窗 → 保存”验收；本机自动化浏览器受策略限制，未生成截图

## 未完成 / 已知问题

- **引用来源未接线**：后端推送 `additional_info`，前端仍未消费，引用角标与来源面板不生效。
- **文档为自编示例**：14 份 Markdown 为演示内容，生产环境需替换为有授权的厂商手册、国标行标和企业 SOP。
- **`.env` 被 git 跟踪**：`agent-service/.env` 在仓库中已被跟踪且包含密钥，本次未提交；建议后续单独改为未跟踪。
- **Jupyter 服务**：新版单元文件为 `~/.config/systemd/user/jupyter-wattsentry.service`，因权限策略未自动 enable；当前通过 `scripts/start-jupyter.sh` 运行，token 仍为 `rano-dev` 以兼容 PyCharm。
- **旧目录残留**：`/home/deploy/projects/rano` 仍存在（约 7.4G），是 IDE 旧运行配置用旧 SDK 启动时重建的 `.venv` 与 `.idea`。已把项目 SDK 指向 `wattsentry/agent-service/.venv`；请在 IDE 中关闭旧项目、重载新项目后手动删除该目录。
