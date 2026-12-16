# Proposal

## Why

现有 Langfuse 实验（`agent-service/scripts/langfuse_dataset.py`）只评测检索层指标（hit@k、MRR），无法判断最终回答是否忠实于上下文、是否切题，也缺少统一的 Bad Case 归因与可复现报告。需要在不新增服务的前提下，对已采集的问答样本同时运行 Ragas 与 DeepEval，把回答质量指标写入同一次 Langfuse 实验并落盘固定产物。

## What Changes

- 在 `agent-service/` 新增 CLI 评测模块（`eval/langfuse_eval/` 及入口脚本），提供 `collect`、`ragas`、`deepeval`、`all` 模式；不新增容器、Compose 服务、端口或独立 FastAPI 应用。
- `collect` 从现有 Langfuse 数据集 `wattsentry-retrieval-v1` 拉取 items，复用现有后端登录与 SSE 对话采集逻辑获取回答与上下文，写入默认采集文件 `agent-service/reports/langfuse_eval/collected.jsonl`；`reference` 按 item id 关联 `agent-service/datasets/wattsentry_retrieval_v1.json` 的 `evidence`，缺失时留空，不伪造。
- 评测模式只读取采集文件；文件缺失或为空时报错并以非 0 退出码提示先运行 `collect`。不按题型过滤，`type=refusal` 样本同样纳入评测。
- Ragas evaluator 使用 `ragas.metrics.collections` 的 Faithfulness、ContextPrecision、ContextRecall；配置 `DASHSCOPE_API_KEY` 时加入 AnswerRelevancy，`llm_factory` 读取 judge 配置；缺 `reference` 时依赖 reference 的指标记 NaN。
- DeepEval evaluator 使用 `OpenAIModel` + `LLMTestCase` 的 AnswerRelevancyMetric 与 FaithfulnessMetric，阈值取 `bad_case_threshold`（默认 `0.7`）。
- 每个指标封装为 async Langfuse evaluator，返回 `Evaluation(name="ragas.*"/"deepeval.*", ...)`；异常或 NaN 返回 `None` 并记录原因，不写 0 分。
- `mode=all` 只调用一次 `dataset.run_experiment`，同时挂载两套 evaluator；metadata 记录 `trigger=cli`、mode、run_name、采集文件、阈值与 judge 模型；实验结束调用 `flush()`。
- 每次运行固定覆写 `agent-service/reports/langfuse_eval/` 下 `ragas_qa.csv`、`deepeval_qa.json`、`bad_cases.csv`、`report_qa.md`，内容只依据实际产物。
- 新增评测配置项 `JUDGE_MODEL`（默认 `deepseek-flash`）、`DEEPSEEK_BASE_URL`（默认 `https://api.deepseek.com`），可选 `DASHSCOPE_EMBED_MODEL`（默认 `text-embedding-v4`）；`.env.example` 只写变量名与默认占位。
- 固定 Ragas 0.4.4 与 DeepEval 4.3.6；若与 backend 的 Python 3.14 不兼容，允许创建独立 Python 3.12 评测虚拟环境（如 `agent-service/.venv-eval`），不修改 backend 镜像与运行环境。
- 新增 Fake-only 单元测试，覆盖 mode 路由、采集行匹配与状态过滤、Evaluation 命名、NaN/异常处理、Bad Case 阈值与产物字段。

## Capabilities

### New Capabilities

- `qa-evaluation`: 基于 Langfuse 数据集的回答质量采集、Ragas/DeepEval 实验评测、固定产物导出与报告生成。

### Modified Capabilities

无。现有检索实验（`hit@*`、MRR）、题库、数据集、已有实验分数与 `test-harness` 的 Fake-first 隔离要求保持不变。

## Impact

- 代码：新增 `agent-service/eval/langfuse_eval/` 与 CLI 入口；修改 `agent-service/app/core/config.py`（新增评测配置组，所有字段带默认值）、`agent-service/.env.example`；可能新增独立评测依赖清单。
- 依赖：评测环境固定 `ragas==0.4.4`、`deepeval==4.3.6`；如与 Python 3.14 兼容则更新 `agent-service/pyproject.toml` 与 `uv.lock`，否则使用独立 Python 3.12 虚拟环境。
- 产物：`agent-service/reports/langfuse_eval/collected.jsonl`、`ragas_qa.csv`、`deepeval_qa.json`、`bad_cases.csv`、`report_qa.md`（运行期生成，不作为预置数据提交）。
- 外部系统：运行 `collect` 需要可访问后端 HTTP 接口；运行评测需要 Langfuse、DeepSeek judge（及可选 DashScope embedding）网络；单元测试不访问任何外部系统。
- 部署：不新增容器、Compose 服务或端口；backend 的 8300 与 Python 3.14 镜像不变。
