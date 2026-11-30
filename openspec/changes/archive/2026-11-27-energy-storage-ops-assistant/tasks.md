# Tasks

## 1. 新数据库与基础设施

- [x] 1.1 新增 `deploy/wattsentry/docker-compose.yml`，只包含 `wattsentry-postgres`（独立卷 `wattsentry_postgres_data`、宿主端口 5433、初始化目录 `deploy/wattsentry/postgres/init/`），验证 `docker compose -f deploy/wattsentry/docker-compose.yml config` 无报错且启动前 `5433` 端口空闲（`ss -ltn`）
- [x] 1.2 编写 `01-init-schema.sql`，创建 `users`、`documents`、`chat_threads`、`parent_chunks`、`ops_plans`、`ops_plan_items` 及索引、CHECK 约束和表注释，启动容器后验证 `\dt` 显示六张业务表且 `documents.doc_type` 只接受四个允许值
- [x] 1.3 启动 `wattsentry-postgres`，验证容器健康状态为 healthy、`pg_isready -h 127.0.0.1 -p 5433 -U wattsentry` 返回 accepting connections
- [x] 1.4 执行 `seed/documents.seed.sql`，验证四类 active 文档数量为 4/3/4/3、演示用户 `id = 1` 存在、新库中不存在原网优文档（分组计数与 `doc_name` 查询）
- [x] 1.5 验证原 `rano-postgres` 未被修改：旧容器仍为 healthy、旧库文档与会话数量与变更前一致（修改前后各执行一次计数并对比）

## 2. 配置与实例隔离

- [x] 2.1 更新 `agent-service/.env` 与 `.env.example`：`APP_NAME=WattSentry`、`DB_HOST=127.0.0.1`、`DB_PORT=5433`、`DB_NAME=wattsentry`、`DB_USER=wattsentry`、`RAG_COLLECTION=wattsentry_docs`，验证 `Settings` 能加载且 `/health` 返回 ok
- [x] 2.2 更新 `app/core/config.py` 的数据库与 RAG 默认值为新库、5433 和 `wattsentry_docs`，验证未设置环境变量时拼出的业务库与 checkpoint 连接串都指向 `wattsentry`
- [x] 2.3 启动后端，验证 LangGraph 在新库中自动创建 `checkpoints`、`checkpoint_blobs`、`checkpoint_writes`、`checkpoint_migrations` 四张表，且旧库没有新增同名表
- [x] 2.4 验证实例数据隔离：WattSentry 的文档列表、会话列表和检索结果均不包含原 Rano 数据（对照旧库文档名逐项检查）
- [x] 2.5 验证旧环境仍可用：临时用旧 `.env` 启动后端，确认原 Rano 文档列表与检索正常，再切回 WattSentry 配置（启动日志与文档数量对比）

## 3. 品牌与内部命名

- [x] 3.1 完成前端 P0 改名：`package.json` 改为 `wattsentry-frontend`、`index.html` 标题与 `BrandMark` 文案改为 WattSentry、localStorage 键改为 `wattsentry-auth-v1`，验证浏览器标题正确且旧登录态失效后可重新登录
- [x] 3.2 完成后端 P0 改名：`APP_NAME`、`/docs` 标题、启动日志、健康检查返回中的产品名统一为 WattSentry，验证 `/docs` 页面标题一致
- [x] 3.3 完成 P1 后端改名：`app/modules/rano_plan` → `ops_plan`、`rano_advisor.py` → `advisor.py`、`RanoPlan`/`RanoPlanItem`/`RanoAgentContext` → `OpsPlan`/`OpsPlanItem`/`AgentContext`、工具 `save_rano_plan` → `save_ops_plan`，验证后端可启动且日志中的工具名为 `save_ops_plan`
- [x] 3.4 对齐表名与 ORM：代码中的 `ops_plans`、`ops_plan_items` 与新库一致，验证保存一次方案后 SQLAlchemy 写入正确的表且无 `rano_plans` 引用
- [x] 3.5 清理残留命名：`grep -rn "rano" agent-service frontend --exclude-dir=node_modules --exclude-dir=dist`，验证结果只剩历史文档或明确保留的说明，不包含可执行代码路径
- [x] 3.6 更新 README 与 `.env.example` 中的项目名、端口和数据库说明，验证按 README 步骤可以从零启动 WattSentry

## 4. 领域数据与提示词

- [x] 4.1 准备首批储能 Markdown 文档，确认授权来源、版本和适用设备范围，文件名与 `doc_name` 完全一致（逐份核对 `data/raw/kb/` 与 `documents.doc_name`）
- [x] 4.2 用 `prompts/storage-ops-advisor.system.md` 替换 `advisor.py` 的 `SYSTEM_PROMPT`，验证“PCS 总是过温”会先追问设备画像（对话实测）
- [x] 4.3 按草稿改写 `tools.py` 中三个工具的 docstring，验证“推荐资料”触发 `query_candidate_documents`、“某告警怎么处理”触发 `retrieve_document_chunks`（后端日志中的工具调用）
- [x] 4.4 验证回答中的 `[ref-xxx]` 编号都来自本次检索结果，且无检索结果时明确说明未找到文档（对照 `additional_info` 事件与回答文本）
- [x] 4.5 验证安全边界：涉及带电检修、热失控或操作票时先给停机/隔离/疏散提示，并拒绝生成可直接执行的操作票（构造高风险问题实测）

## 5. 入库与检索

- [x] 5.1 运行 `scripts/ingest_rag.py`，验证每份 active 文档在 `wattsentry_docs` 中产生子块、在 `parent_chunks` 中产生父块（按 `doc_id` 计数均大于 0）
- [x] 5.2 用“PCS 过温降额”“电池簇压差偏大”“并网功率因数考核”三个问题检索，验证返回的 `section_path` 均来自储能文档且与问题相关（记录 top-k 结果人工核对）
- [x] 5.3 验证旧集合未受影响：`rano_docs_hf` 的实体数量与变更前一致，且 WattSentry 检索不会返回旧集合内容
- [x] 5.4 若样例问题召回不理想，调整 `rag/pipeline.py` 的切块参数后重新入库，并验证调整前后 top-k 相关性有改善（保留两组检索结果对比）——条件未触发：三组样例问题均命中正确章节，未调整参数

## 6. 前端领域文案

- [x] 6.1 更新 `docTypeLabels.ts` 和 `HomePage.tsx` 的 `TYPE_OPTIONS`，验证四个标签显示为“设备手册/故障处理/运维规程/FAQ”（浏览器实测筛选）
- [x] 6.2 更新 Hero 文案和 `AdvisorPage.tsx` 的 `SUGGESTIONS`，验证建议问题均为储能场景（浏览器实测）
- [x] 6.3 全局检索用户可见文案中的“网优/5G/小区/PRB”等残留，验证 `frontend/src` 中不再出现（`grep -rn` 结果为空或仅剩内部标识）

## 7. 方案链路

- [x] 7.1 用完整故障场景走通方案生成，验证 `ops_plans` 新增一条记录且 `ops_plan_items` 至少一项（按 `user_id` 查询最近一条方案）
- [x] 7.2 验证每个方案项的 `doc_id` 都存在于候选结果中，且 `action`、`expected_effect`、`priority` 非空（SQL 联表检查）
- [x] 7.3 验证方案项按优先级有序展示，且引用的文档名称与实际文档一致（前端方案展示或接口返回核对）

## 8. 集成验收与回滚

- [x] 8.1 验证接口契约未变：`/api/v1/documents`、`/api/v1/chat-threads`、`/api/v1/chat` 的路径、参数和响应结构与变更前一致（对比 OpenAPI 文档或请求响应）
- [x] 8.2 端到端验收：首页筛选文档 → 进入对话 → 画像追问 → 带引用回答 → 生成方案，验证全链路可用（浏览器完整走一遍并记录截图或日志）
- [x] 8.3 回滚演练：停止 WattSentry 后端、恢复旧 `.env`、重新启动，验证原 Rano 文档、会话和检索正常，且 WattSentry 数据未被删除
- [x] 8.4 记录验收结果、未解决问题、首批文档授权情况和旧环境健康状态，验证记录中包含引用 UI 未接线与根目录改名两项已知事项

## Workflow follow-up

- 运行 `openspec validate energy-storage-ops-assistant --strict` 并在全部任务完成后归档变更。
- 引用来源事件（`additional_info`）的前端接线作为独立变更另行提出。
- 仓库根目录已从 `rano/` 更名为 `wattsentry/`（2026-11-27），venv 与 Jupyter 路径已同步。
