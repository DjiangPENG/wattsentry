# Design

## Context

现有检索评测由 `agent-service/scripts/langfuse_dataset.py` 承担：它把知识库父块生成的题同步到 Langfuse 数据集 `wattsentry-retrieval-v1`，再通过 `dataset.run_experiment` 或 `client.run_experiment` 计算 hit@k、MRR 等检索指标，结果写 `agent-service/datasets/langfuse_last_run.json`。端到端回答采集由 `eval/run_baseline.py --dump-answers` 完成，走真实 HTTP 登录与 SSE 接口，产物是 `reports/u1_e2e.json`，采集对象是 `eval/questions.json` 的 40 题（`q001..`），与 `wattsentry-retrieval-v1` 的 UUID item 不是同一套题库。

约束：

- 不新增容器、Compose 服务、端口或独立 FastAPI 应用；backend 固定 Python 3.14（`agent-service/Dockerfile`），评测沿用 CLI 形态。
- 测试在导入期实例化 `Settings`，新增配置项必须有默认值；`tests/conftest.py` 禁网并隔离 `.env`。
- 现有 `scripts/langfuse_dataset.py`、`eval/questions.json`、`datasets/wattsentry_retrieval_v1.json` 与已有实验分数不得改动。
- backend 的显存配置 `RAG_EMBEDDING_DEVICE=cpu` 与 Milvus 集合 `wattsentry_docs` 不得改动。

## Goals / Non-Goals

**Goals:**

- 以 `wattsentry-retrieval-v1` 为唯一评测数据集，完成采集、双框架同实验评测、固定产物导出。
- 评测失败与 NaN 显式保留原因，不伪装成 0 分，不伪造 reference 或上下文。
- 保持 backend 运行时与现有检索实验完全不受影响。

**Non-Goals:**

- 不改造 `scripts/langfuse_dataset.py` 的检索实验、`SCORE_NAMES` 校验或提交门禁。
- 不迁移或重采 `eval/questions.json` 的 40 题端到端采集流程。
- 不新增 Web UI、HTTP 评测路由或常驻服务。
- 不做自动化归因模型；`attribution` 只给固定候选的初步建议。

## Decisions

### 1. 独立 CLI 模块，复用现有客户端与采集逻辑

新增 `agent-service/eval/langfuse_eval/` 包与入口 `eval/run_qa_eval.py`（或 `python -m eval.run_qa_eval`），子命令 `collect` 与评测模式 `ragas|deepeval|all`。复用 `app.core.config.settings`、`app.core.observability.get_langfuse()` 与 `eval/run_baseline.py` 的登录/SSE 采集函数，不启动 HTTP 服务。

替代方案是把评测挂到 backend FastAPI 路由（原示例的 webhook 形态），但需要新增鉴权、开关、运行时依赖并扩大 backend 镜像，与“不新增端口/容器、不动 backend”的约束冲突，排除。

### 2. 采集以 Langfuse 数据集 item 为准，reference 取 seed evidence

`collect` 从 Langfuse 拉取 `wattsentry-retrieval-v1` 的 items，按 item 顺序调用本地后端 `/api/v1/chat` 采集 answer 与 `additional_info` refs，写入 `agent-service/reports/langfuse_eval/collected.jsonl`。每条记录至少包含：

```json
{
  "id": "<dataset item id>",
  "question": "...",
  "answer": "...",
  "contexts": ["ref content..."],
  "refs": [{"number": 1, "content": "...", "doc_id": 101}],
  "reference": "<seed evidence or empty>",
  "type": "<optional>",
  "status": "ok | missing | no_context | error",
  "error": null
}
```

`reference` 按 item id 查 `agent-service/datasets/wattsentry_retrieval_v1.json` 中同 id item 的 `evidence`；找不到或为空则留空。由于数据集 item 的 UUID 与 seed 一致（`sync_seed` 以 seed item id 创建 dataset item），不需要额外映射表。

匹配优先级：`item.id` → `metadata.id` → `input.id` → `question`。`wattsentry-retrieval-v1` 的 `metadata` 不存 id，因此 `item.id` 是主键；其余回退用于本地调试或未来数据集。

`collect` 需要后端运行及评测账号凭据（沿用 `eval/run_baseline.py` 的 `--username`/`--password` 或 `WATTSENTRY_PASSWORD`），日志与采集文件不写密码。

### 3. 评测任务只读采集文件，不重新生成回答

`task(*, item)` 只做查表，不调用后端。匹配不到或状态非 `ok` 时返回明确 status（`missing`/`no_context`/`error`），对应 evaluator 见状态直接跳过，不构造内容。`reference` 为空时 ContextPrecision/ContextRecall 跳过并记 NaN。`type=refusal` 不过滤，与普通样本走同一流程。

### 4. Ragas 与 DeepEval 作为独立 async evaluator 模块

- `ragas_eval.py`：懒导入 `ragas.metrics.collections`、`llm_factory`、`embedding_factory`。`llm_factory` 使用 `JUDGE_MODEL`、`provider="openai"`、`AsyncOpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL, timeout=180, max_retries=3)`、`max_tokens=16384`；配置 `DASHSCOPE_API_KEY` 时用 `embedding_factory(provider="openai", model=DASHSCOPE_EMBED_MODEL, client=AsyncOpenAI(...))` 加入 AnswerRelevancy。调用命名参数 `ascore`：
  - `Faithfulness(user_input, response, retrieved_contexts)`
  - `ContextPrecision(user_input, reference, retrieved_contexts)`
  - `ContextRecall(user_input, retrieved_contexts, reference)`
  - `AnswerRelevancy(user_input, response)`
  
  每个指标包装为 async Langfuse evaluator，返回 `Evaluation(name=f"ragas.{metric.name}", value=float(result.value), comment=result.reason, metadata={"framework": "ragas", "judge_model": JUDGE_MODEL})`；异常或 NaN 返回 `None` 并记录原因。
- `deepeval_eval.py`：懒导入 `OpenAIModel`、`LLMTestCase`、`AnswerRelevancyMetric`、`FaithfulnessMetric`。judge 使用 `OpenAIModel(model=JUDGE_MODEL, api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL, temperature=0)`；指标 threshold=`bad_case_threshold`、`include_reason=True`；`await metric.a_measure(case)` 后返回 `Evaluation(name=f"deepeval.{metric_name}", value=float(metric.score), comment=metric.reason, metadata={"framework": "deepeval", "judge_model": JUDGE_MODEL})`；score 为 None/NaN 或异常返回 `None` 并记录原因。

懒导入保证未安装 ragas/deepeval 的 backend `.venv` 仍能导入评测模块运行 Fake 测试；真实依赖只在评测执行时加载。

替代方案是把两框架指标合成一个 evaluator 函数，但会丢失 per-metric 失败隔离与独立命名，排除。

### 5. 实验执行：一次 dataset.run_experiment

评测模式从 Langfuse 拉取 `wattsentry-retrieval-v1`，使用采集文件构造 task，按 mode 组装 evaluator 列表后只调用一次 `dataset.run_experiment`；`mode=all` 同时传入两套 evaluator，使 `ragas.*` 与 `deepeval.*` 落在同一 item 结果与 trace。metadata 写入 `trigger="cli"`、`mode`、`run_name`、`collected_file`、`bad_case_threshold`、`judge_model`。`run_name` 缺省格式参考 `langfuse_dataset.default_run_name()`，例如 `<mode>-<git短sha>-<UTC时间>`。运行结束显式 `flush()`。

不复用 `scripts/langfuse_dataset.py:run_experiment`，因为它固定检索 task、强制校验 `SCORE_NAMES` 且会写入检索结果文件；新增独立函数避免回归。

### 6. 配置项与模型命名

在 `app/core/config.py` 新增 `EvalSettings`（挂到 `Settings.eval`），所有字段带默认值：

- `JUDGE_MODEL` 默认 `deepseek-flash`
- `DEEPSEEK_BASE_URL` 默认 `https://api.deepseek.com`
- `DASHSCOPE_EMBED_MODEL` 默认 `text-embedding-v4`

API key 沿用 `settings.llm.api_key`（`DEEPSEEK_API_KEY`）与 `settings.rag.dashscope_api_key`（`DASHSCOPE_API_KEY`）。`.env.example` 仅补充变量名与默认占位，不写真实值。生成侧模型标签取 `settings.llm.chat_model`（`CHAT_MODEL`）。

### 7. 固定产物与报告

产物目录 `agent-service/reports/langfuse_eval/`：

- `ragas_qa.csv`：列 `id,question,answer,contexts,faithfulness,context_precision,context_recall,answer_relevancy,trace_id`；`contexts` 为条数；未配置 AnswerRelevancy 或失败写 `NaN`。
- `deepeval_qa.json`：数组，每项 `{id,question,answer,metrics:{answer_relevancy,faithfulness},reasons:{answer_relevancy,faithfulness},trace_id}`；未跑或失败为 `null`，reason 保留 `metric.reason` 或错误原因。
- `bad_cases.csv`：列 `id,question,answer,ragas_faithfulness,ragas_context_precision,ragas_context_recall,ragas_answer_relevancy,deepeval_faithfulness,deepeval_answer_relevancy,low_metrics,reason,context_summary,attribution`。候选规则：任一核心指标 `< bad_case_threshold`、为 NaN 或评测报错。`low_metrics` 分号连接触发指标；`reason` 汇总 DeepEval reason、Ragas reason 或报错；`context_summary` 为每条 ref 的 number 与前 120 字摘要；`attribution` 从固定候选中选取：检索漏召回或排序问题 / 提示词或回答风格问题 / 上下文噪声或逻辑问题 / 采集或评测异常 / 待人工复核。同一样本多指标触发合并为一行。
- `report_qa.md`：生成时间、run_name、mode、数据集名/seed 路径与条数/sha256、采集文件路径与条数/sha256、judge 模型与生成侧模型标签（`CHAT_MODEL` 仅标签）、采集来源、有效样本 n、跳过与 NaN 数、阈值说明（默认值非官方统一标准，需人工标注校准）、各指标均值/中位数/及格率/有效 n、低分与 Bad Case 摘要并关联 `bad_cases.csv`、复跑命令示例。报告只读取本次实际产物；单框架模式注明未运行框架。

### 8. 依赖与 Python 版本策略

优先在 backend 的 Python 3.14 环境验证 `ragas==0.4.4`、`deepeval==4.3.6` 是否可安装运行；可兼容则加入主依赖并同步 `uv.lock`，不可兼容则新建独立 Python 3.12 虚拟环境（例如 `agent-service/.venv-eval`）与固定 requirements 文件，不改 `Dockerfile`、`pyproject.toml` 的 `requires-python` 或 backend `.venv`。两条路径都以实际验证结果为准，在交付中写明安装与运行命令。

为避免 import 失败，评测模块对 ragas/deepeval 使用函数内懒导入；Fake 测试通过依赖注入替身运行，不要求安装真实包。

### 9. 测试策略

新增 `tests/test_langfuse_qa_eval.py`（或拆分），全部 Fake：

- 模式路由：`ragas`/`deepeval`/`all` 组装 evaluator 与单次 `dataset.run_experiment` 调用断言。
- 匹配与过滤：item.id/metadata.id/input.id/question 回退；`status` 为 `ok`/`missing`/`no_context`/`error`；refusal 样本不跳过；空 reference 记 NaN。
- Evaluation 命名与 metadata：`ragas.*` 与 `deepeval.*`；异常/NaN 返回 `None`，不产生 0 分。
- 产物：四类文件列/字段/`NaN`/`null`/Bad Case 阈值边界与归因、报告中对未运行框架的说明。
- 配置默认值：`JUDGE_MODEL`、`DEEPSEEK_BASE_URL`、`DASHSCOPE_EMBED_MODEL` 默认值。
- 不触网、不连真实 Langfuse/后端/Milvus/数据库/模型，沿用 `conftest.py`。

## Risks / Trade-offs

- [Ragas 0.4.4 / DeepEval 4.3.6 可能与 Python 3.14 或现有依赖版本冲突] → 先做安装与 import 验证；不兼容时启用独立 Python 3.12 评测环境，保持 backend 3.14 不受影响。
- [`wattsentry-retrieval-v1` 题目与本地 seed 可能因知识库变化不同步，导致 reference 缺失或匹配失败] → 采集文件与报告中显式记录 seed sha256、缺失数量与 NaN 数量；缺失时记 NaN 而非 0。
- [采集依赖真实后端登录凭据与运行中的服务] → 仅 `collect` 需要；评测与单测只读采集文件，失败样本记明确状态。
- [`dataset.run_experiment` 与旧数据集 items 的 metadata 不含 id，匹配易错] → 以 `item.id` 为主键并写测试覆盖回退链。
- [评测失败可能被误读为 0 分] → 统一用 `None`/`NaN`/`null` 表示未评分并在报告单列跳过与 NaN 数。
- [Langfuse 侧指标/评分列依赖 SDK 5.x 行为，异步 evaluator 异常处理不当会中断整批] → 每个指标 evaluator 内捕获异常返回 `None`；用 Fake 测异常路径。
- [新增依赖可能触发提交门禁中的 40 题检索评测（改动 `app/core/` 时）] → `app/core/config.py` 变更需保证不改变现有配置默认值语义，并准备 Postgres/Milvus 服务后正常通过门禁，不绕过。

## Migration Plan

1. 合入评测模块、配置项与测试；默认配置不改变 backend 启动与对话行为。
2. 如新建独立 Python 3.12 评测环境，按交付命令创建并安装固定依赖；backend 镜像与部署不变。
3. 运行 `collect` 生成 `reports/langfuse_eval/collected.jsonl`，再运行 `ragas`/`deepeval`/`all` 验证 Langfuse 实验与四类产物。
4. 回滚：删除新增评测模块、配置项与运行产物即可；不涉及数据库、Milvus 或已有数据集/分数的迁移。

## Open Questions

无。入口形态、数据集、reference 来源、refusal 处理、模型配置、产物目录与 Python 兼容策略均已在实施前确认。
