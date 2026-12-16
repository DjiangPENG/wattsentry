# Tasks

## 1. 依赖与 Python 兼容性验证

- [x] 1.1 在 `agent-service` 的 Python 3.14 `.venv` 尝试安装固定版本 `ragas==0.4.4` 与 `deepeval==4.3.6`（临时验证或解析依赖），记录实际结果；兼容则把它们加入 `agent-service/pyproject.toml` 并运行 `uv lock` 同步 `uv.lock`，验证 `uv sync`/`.venv/bin/python -X utf8 -c "import ragas, deepeval"` 成功
- [x] 1.2 若 3.14 不兼容，创建独立 Python 3.12 评测虚拟环境（如 `agent-service/.venv-eval`）与固定 requirements 文件（`ragas==0.4.4`、`deepeval==4.3.6` 及运行依赖），验证 `.venv-eval/bin/python -c "import ragas, deepeval"` 成功，且 `Dockerfile` 与 backend `.venv` 未被修改（`git diff -- agent-service/Dockerfile`）
- [x] 1.3 确认评测模块将对 ragas/deepeval 使用函数内懒导入：在未安装这两个包的 backend `.venv` 中验证 `import` 评测模块不报错（用一个临时导入命令或首条 Fake 测试验证）

## 2. 评测配置层

- [x] 2.1 在 `app/core/config.py` 新增评测配置组（`JUDGE_MODEL` 默认 `deepseek-flash`、`DEEPSEEK_BASE_URL` 默认 `https://api.deepseek.com`、`DASHSCOPE_EMBED_MODEL` 默认 `text-embedding-v4`），全部字段带默认值并挂到 `Settings`；新增单元测试断言三项默认值与显式环境变量覆盖均正确，运行通过
- [x] 2.2 在 `.env.example` 增加上述变量名与默认占位/注释（不写真实密钥），用 `grep` 核对变量名与 `config.py` 的 alias 一一对应；运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q tests/test_environment.py` 通过

## 3. CLI 入口与采集模块

- [x] 3.1 新增 `agent-service/eval/langfuse_eval/` 包与 CLI 入口（`eval/run_qa_eval.py`，支持 `collect|ragas|deepeval|all` 与 `--run-name`、`--limit`、`--collected-file`、`--bad-case-threshold`），未知模式返回非 0 退出码并打印允许值；新增参数解析单元测试并通过
- [x] 3.2 实现采集文件前置检查：默认路径 `agent-service/reports/langfuse_eval/collected.jsonl`，文件不存在、为空或无有效样本时返回非 0 并提示先运行 `collect`，不调用 Langfuse；Fake 单元测试覆盖三种情况并通过
- [x] 3.3 实现 `collect`：复用 `eval/run_baseline.py` 的登录/会话/SSE 采集逻辑，拉取 Langfuse 数据集 `wattsentry-retrieval-v1` 的 items，并按 item id 关联 `datasets/wattsentry_retrieval_v1.json` 的 `evidence` 作为 `reference`，写入 JSONL（字段 `id,question,answer,contexts,refs,reference,status,error` 及可得的 `type`）；Fake 单元测试覆盖采集成功、seed 缺失/evidence 为空、采集失败状态与不伪造内容并通过
- [x] 3.4 在 `agent-service/README.md` 增加「回答质量评测（Langfuse + Ragas + DeepEval）」使用说明（collect 前提、模式、参数、模型环境变量、产物路径与复跑命令），逐条核对命令参数与 CLI 实际帮助输出一致

## 4. 样本匹配与 task

- [x] 4.1 实现匹配优先级 `item.id` → `metadata.id` → `input.id` → `question` 与 `task(*, item)` 返回 `{answer, contexts, refs, reference, status, ...}`；Fake 单元测试覆盖四种匹配路径及匹配不到返回 `missing`，并通过
- [x] 4.2 实现有效样本过滤：仅 `status=ok` 且回答非空、contexts 非空计入；空 contexts 返回 `no_context`，采集错误返回 `error`；不按题型过滤，`type=refusal` 正常进入评测；新增单元测试覆盖各状态与 refusal 样本并通过

## 5. Ragas evaluator

- [x] 5.1 实现 Ragas evaluator 模块：懒导入 `ragas.metrics.collections` 与 `llm_factory`/`embedding_factory`，按 `JUDGE_MODEL`、`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`（timeout=180、max_retries=3、max_tokens=16384）配置 judge；配置 `DASHSCOPE_API_KEY` 时加入 AnswerRelevancy；按规范命名参数调用 `ascore`；Fake 测试用注入的假 metric/client 断言参数传递与 `Evaluation(name="ragas.*", metadata={framework:"ragas", judge_model:...})` 并通过
- [x] 5.2 实现 Ragas 失败与边界处理：指标异常或结果为 NaN 返回 `None` 并记录原因，不产生 0 分；`reference` 为空时 ContextPrecision/ContextRecall 记 NaN，其余指标照常；Fake 单元测试覆盖异常、NaN、空 reference 并通过

## 6. DeepEval evaluator

- [x] 6.1 实现 DeepEval evaluator 模块：懒导入 `OpenAIModel`/`LLMTestCase`/`AnswerRelevancyMetric`/`FaithfulnessMetric`，config 满足 model/api_key/base_url/temperature=0，threshold 取 `bad_case_threshold`、include_reason=True，`await metric.a_measure(case)`；Fake 测试断言构造参数、Evaluation 名称 `deepeval.*`、value/comment/metadata 并通过
- [x] 6.2 实现 DeepEval 失败处理：score 为 None/NaN 或调用异常返回 `None` 并记录原因，不写 0 分；Fake 单元测试覆盖并通过

## 7. 实验编排与 mode 路由

- [x] 7.1 实现实验执行：从 Langfuse 拉取 `wattsentry-retrieval-v1`，只调用一次 `dataset.run_experiment`；`mode=all` 挂载 Ragas 与 DeepEval 两套 evaluator，`ragas`/`deepeval` 只挂对应框架；metadata 写 `trigger=cli`、`mode`、`run_name`、`collected_file`、`bad_case_threshold`、`judge_model`，结束后调用 `flush()`；缺省 `run_name` 含 mode 与 UTC 时间；Fake 客户端单元测试断言调用次数、evaluator 列表、metadata 与 flush 并通过
- [x] 7.2 验证不破坏现有检索实验：运行 `tests/test_langfuse_dataset.py` 全部通过，并用 `git diff -- agent-service/scripts/langfuse_dataset.py` 确认未修改既有逻辑

## 8. 固定产物导出与报告

- [x] 8.1 实现并覆写 `agent-service/reports/langfuse_eval/ragas_qa.csv`（九列固定，contexts 为条数，未配置/失败写 `NaN`，trace_id 取实验条目）与 `deepeval_qa.json`（数组结构固定，未跑/失败为 `null`，保留 reason/错误原因）；Fake 单元测试断言列名、行数、字段值并通过
- [x] 8.2 实现并覆写 `bad_cases.csv`：阈值默认 0.7，低于阈值/NaN/报错入选，`low_metrics` 分号列举，`reason` 汇总来源，`context_summary` 取 ref 编号与前 120 字摘要，`attribution` 使用固定候选，多指标触发合并一行；Fake 单元测试覆盖阈值边界、多指标合并、报错与 NaN 入选并通过
- [x] 8.3 实现并覆写 `report_qa.md`：包含生成时间、run_name、mode、数据集名与 seed/采集文件路径/条数/sha256、judge 与 `CHAT_MODEL` 标签、采集来源、有效样本 n、跳过与 NaN 数、阈值说明（非官方统一标准、生产需人工标注校准）、各指标均值/中位数/及格率/有效 n、Bad Case 摘要并关联 `bad_cases.csv`、复跑命令；单框架模式注明未运行框架；Fake 单元测试断言字段与单框架说明并通过
- [x] 8.4 为 `agent-service/reports/langfuse_eval/` 下的运行产物补充 `.gitignore`（如采集文件与运行产物不应提交）并验证 `git status --short` 不出现密钥或临时采集数据；用 `grep` 确认 `.env.example` 与文档无真实密钥

## 9. 集成验证

- [x] 9.1 运行完整测试套件 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`，要求全部通过且无真实网络/数据库连接；如启用独立 3.12 环境，另行运行新增评测测试并记录结果
- [x] 9.2 在可用环境按 README 命令执行 `collect`（需后端运行与凭据）后分别运行 `ragas`、`deepeval`、`all`，验证 Langfuse 实验条目在 `all` 下同时含 `ragas.*` 与 `deepeval.*`、四类产物字段完整且报告与产物一致；不可执行真实服务时记录未验证原因与 Fake 验证证据

## Workflow follow-up

- 评审通过后归档变更，确认 `qa-evaluation` 规格合并到主规格。
