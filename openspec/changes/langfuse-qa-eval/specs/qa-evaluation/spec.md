# Spec Delta

## Purpose

定义 WattSentry 的回答质量评测能力：从 Langfuse 数据集采集问答样本，在同一实验中产出 Ragas 与 DeepEval 指标，并固定导出指标表、Bad Case 表与可复现报告，用于回答质量对比与回归排查。

## ADDED Requirements

### Requirement: CLI 评测入口与前置检查

系统 SHALL 提供命令行评测入口，支持 `collect`、`ragas`、`deepeval`、`all` 模式，并支持 `--run-name`、`--limit`、`--collected-file`、`--bad-case-threshold` 参数；评测模式只接受 `ragas`、`deepeval`、`all`，`run_name` 缺省时按 mode 与 UTC 时间生成。MUST NOT 新增独立 HTTP 服务、容器、Compose 服务或端口。

#### Scenario: 未知模式被拒绝

- **WHEN** 调用方传入 `--mode collect` 以外的未知评测模式，如 `--mode ragas,deepeval`
- **THEN** CLI 返回非 0 退出码并输出允许的 mode 列表

#### Scenario: 采集文件不存在

- **WHEN** 评测模式运行时 `--collected-file` 指向的文件不存在、为空或不含有效样本
- **THEN** CLI 返回非 0 退出码，提示先运行 collect，且不发起 Langfuse 实验

#### Scenario: 缺省 run_name

- **WHEN** 调用方未提供 `--run-name`
- **THEN** 实验使用包含 mode 与 UTC 时间戳的 `run_name`

### Requirement: 数据集采集与 reference 关联

`collect` SHALL 从 Langfuse 数据集 `wattsentry-retrieval-v1` 拉取 items，通过现有后端对话接口逐条采集回答与 refs，并写入采集文件；每条采集行 SHALL 包含 `id`、`question`、`answer`、`contexts`、`refs`、`reference`、`status`、`error`（及可得的 `type`）。`reference` SHALL 按 item id 关联 `agent-service/datasets/wattsentry_retrieval_v1.json` 的 `evidence`，缺失或为空时留空，MUST NOT 补造。

#### Scenario: 采集成功

- **WHEN** 对数据集 item 调用 collect 且后端返回回答与引用
- **THEN** 采集行状态为 `ok`，`contexts` 来自 `refs[].content`，有对应 seed 时 `reference` 为 seed 的 `evidence`

#### Scenario: seed 无对应项

- **WHEN** 某个 item 在本地 seed 中找不到对应 id 或 evidence 为空
- **THEN** 该采集行的 `reference` 为空字符串或 null，不生成替代文本

#### Scenario: 采集失败

- **WHEN** 后端登录失败、请求报错或 SSE 返回 error
- **THEN** 对应采集行记录非 `ok` 状态与错误信息，不伪造回答

### Requirement: 采集行匹配与有效样本过滤

评测任务 SHALL 按 `item.id` → `metadata.id` → `input.id` → `question` 的优先级将数据集 item 匹配到采集行；只有 `status` 为 `ok` 且回答非空、contexts 非空的样本才 SHALL 计入指标，缺失或失败的样本 MUST 返回 `missing`、`no_context` 或 `error` 等明确状态。评测 MUST NOT 重新调用后端生成回答；MUST NOT 按题型过滤，`type=refusal` 样本同样纳入评测。

#### Scenario: 按 item id 匹配

- **WHEN** 数据集 item 的 `id` 与采集行 `id` 相同
- **THEN** 任务返回该采集行的回答、上下文与 reference

#### Scenario: 匹配不到采集行

- **WHEN** 数据集 item 在任何匹配键下都找不到采集行
- **THEN** 任务返回 `status=missing`，不生成回答或上下文，该样本不计分

#### Scenario: 无上下文与 refusal 样本

- **WHEN** 采集行 `refs` 为空，或采集样本 `type=refusal` 且回答与上下文非空
- **THEN** 前者返回 `status=no_context` 不计分；后者按正常样本计分，不被过滤

### Requirement: Ragas 指标与失败处理

评测 SHALL 使用 Ragas 0.4.4 的 collections 指标 Faithfulness、ContextPrecision、ContextRecall；配置 `DASHSCOPE_API_KEY` 时 SHALL 加入 AnswerRelevancy（embedding 模型取 `DASHSCOPE_EMBED_MODEL`，默认 `text-embedding-v4`）。每个指标 MUST 返回 Langfuse `Evaluation(name="ragas.<metric>", metadata.framework="ragas", metadata.judge_model=...)`；指标异常或值为 NaN 时 MUST 返回 `None` 并记录原因，MUST NOT 写成 0 分。`reference` 为空时 ContextPrecision 与 ContextRecall MUST 记为 NaN。

#### Scenario: Ragas 指标命名

- **WHEN** Faithfulness 返回有效分数
- **THEN** 实验条目包含名为 `ragas.faithfulness` 的 Evaluation，值等于得分，metadata 标明 framework 与 judge_model

#### Scenario: 指标异常

- **WHEN** Ragas 指标调用抛出异常或返回 NaN
- **THEN** 对应 evaluator 返回 `None`，记录错误原因，不产生 0 分 Evaluation

#### Scenario: 无 reference

- **WHEN** 样本 `reference` 为空
- **THEN** ContextPrecision 与 ContextRecall 记 NaN，其余 Ragas 指标照常执行

### Requirement: DeepEval 指标与失败处理

评测 SHALL 使用 DeepEval 4.3.6 的 OpenAIModel（model 取 `JUDGE_MODEL`，api_key 取 `DEEPSEEK_API_KEY`，base_url 取 `DEEPSEEK_BASE_URL`，temperature=0）构造 LLMTestCase，并执行 AnswerRelevancyMetric 与 FaithfulnessMetric（threshold 取 `bad_case_threshold`，include_reason=True）。每个指标 MUST 返回 `Evaluation(name="deepeval.<metric>", metadata.framework="deepeval", metadata.judge_model=...)`；score 为 None/NaN 或调用异常时 MUST 返回 `None` 并记录原因，MUST NOT 写成 0 分。

#### Scenario: DeepEval 指标命名

- **WHEN** AnswerRelevancyMetric 测得有效分数
- **THEN** 实验条目包含名为 `deepeval.answer_relevancy` 的 Evaluation，值为 float 分数，comment 为 metric reason

#### Scenario: DeepEval 指标失败

- **WHEN** DeepEval 指标返回 None/NaN 或抛出异常
- **THEN** 对应 evaluator 返回 `None` 并保留错误原因，不产生 0 分 Evaluation

### Requirement: 单次实验与 mode 路由

评测 SHALL 调用一次 `dataset.run_experiment`。`mode=all` 时 evaluators MUST 同时包含 Ragas 与 DeepEval，二者评分落在同一实验条目；`mode=ragas` 或 `mode=deepeval` 时 MUST 只挂载对应框架。metadata SHALL 包含 `trigger="cli"`、`mode`、`run_name`、`collected_file`、`bad_case_threshold`、`judge_model`；实验结束后 MUST 调用 `flush()`。

#### Scenario: all 模式单次实验

- **WHEN** 以 `mode=all` 运行评测
- **THEN** 只调用一次 `dataset.run_experiment`，同一条目的 evaluations 同时出现 `ragas.*` 与 `deepeval.*`

#### Scenario: 单框架模式

- **WHEN** 以 `mode=ragas` 或 `mode=deepeval` 运行评测
- **THEN** evaluators 只包含所选框架，另一框架不出现在实验与产物中

#### Scenario: 实验元数据与刷新

- **WHEN** 任意评测模式结束
- **THEN** 实验 metadata 含约定的六个字段，且已调用 `flush()`

### Requirement: 固定产物 ragas_qa.csv

每次评测 SHALL 覆写 `agent-service/reports/langfuse_eval/ragas_qa.csv`，列固定为 `id,question,answer,contexts,faithfulness,context_precision,context_recall,answer_relevancy,trace_id`；`contexts` 为上下文条数；未配置 AnswerRelevancy 或指标失败写 `NaN`；`trace_id` 取实验条目 trace id。

#### Scenario: 写出 Ragas 指标表

- **WHEN** `mode=ragas` 或 `all` 运行完成
- **THEN** `ragas_qa.csv` 逐样本包含约定的九列，未运行或失败指标为 `NaN`

### Requirement: 固定产物 deepeval_qa.json

每次运行 SHALL 覆写 `agent-service/reports/langfuse_eval/deepeval_qa.json`，内容为数组，每项包含 `{id,question,answer,metrics:{answer_relevancy,faithfulness},reasons:{answer_relevancy,faithfulness},trace_id}`；未跑或失败指标为 `null`，reason 保留 `metric.reason` 或错误原因。

#### Scenario: 写出 DeepEval 结果

- **WHEN** `mode=deepeval` 或 `all` 运行完成
- **THEN** `deepeval_qa.json` 每项含约定的 metrics、reasons 与 trace_id，失败指标为 `null`

### Requirement: Bad Case 筛选与归因

每次评测 SHALL 覆写 `agent-service/reports/langfuse_eval/bad_cases.csv`，列为约定列；任一核心指标小于 `bad_case_threshold`、为 NaN 或评测报错时 SHALL 入选；`low_metrics` 以分号列出触发指标，`reason` 汇总 DeepEval reason、Ragas reason 或报错，`context_summary` 为每条 ref 的编号与前 120 字摘要，`attribution` MUST 使用固定候选之一。同一样本多指标触发只 SHALL 保留一行。

#### Scenario: 低于阈值入选

- **WHEN** 某样本 faithfulness 为 0.5 且 `bad_case_threshold` 为 0.7
- **THEN** 该样本出现在 `bad_cases.csv` 中且仅一行，`low_metrics` 包含对应指标

#### Scenario: 指标报错或 NaN 入选

- **WHEN** 某样本某项指标为 NaN 或评测报错
- **THEN** 该样本入选 Bad Case，`reason` 含错误原因

#### Scenario: 阈值边界

- **WHEN** 某样本全部核心指标均等于 `bad_case_threshold` 且无 NaN/报错
- **THEN** 该样本不入选 Bad Case

### Requirement: 评测报告

每次评测 SHALL 覆写 `agent-service/reports/langfuse_eval/report_qa.md`，包含生成时间、run_name、mode、数据集名 `wattsentry-retrieval-v1`、seed 与采集文件路径及条数和 sha256、judge 模型与生成侧模型标签（取 `CHAT_MODEL`）、采集来源、有效样本数、跳过与 NaN 数、`bad_case_threshold`（注明为默认阈值，非官方统一标准，生产需人工标注校准）、各指标均值/中位数/及格率/有效 n、低分与 Bad Case 摘要并关联 `bad_cases.csv`、复跑命令示例。报告 MUST 只依据实际产物，MUST NOT 补造数据；单一框架模式 MUST 注明未运行的另一框架。

#### Scenario: 完整报告内容

- **WHEN** 评测运行完成
- **THEN** `report_qa.md` 包含约定字段与统计，并引用 `bad_cases.csv` 与复跑命令

#### Scenario: 单框架模式说明

- **WHEN** 以 `mode=ragas` 运行
- **THEN** 报告注明 DeepEval 未运行，不给出 DeepEval 指标统计

### Requirement: 评测配置与部署边界

系统 SHALL 新增 `JUDGE_MODEL`（默认 `deepseek-flash`）与 `DEEPSEEK_BASE_URL`（默认 `https://api.deepseek.com`）配置项，所有新增配置 MUST 有默认值并写入 `.env.example`（只写占位与默认值，MUST NOT 写实际密钥）。评测 MUST 固定 Ragas 0.4.4 与 DeepEval 4.3.6；若与 backend 的 Python 3.14 不兼容，SHALL 使用独立 Python 3.12 评测虚拟环境，MUST NOT 修改 backend 镜像、运行环境、Milvus 集合、现有检索实验逻辑、数据集或已有实验分数。

#### Scenario: 配置默认值

- **WHEN** 未设置 `JUDGE_MODEL` 与 `DEEPSEEK_BASE_URL`
- **THEN** 评测使用 `deepseek-flash` 与 `https://api.deepseek.com`

#### Scenario: 不兼容时独立环境

- **WHEN** Ragas 0.4.4 或 DeepEval 4.3.6 无法在 Python 3.14 安装或运行
- **THEN** 评测可在独立 Python 3.12 虚拟环境执行，backend 的 3.14 环境与镜像保持不变

### Requirement: Fake-only 评测测试

系统 SHALL 为评测模块提供 Fake-only 单元测试，覆盖 mode 路由、采集行匹配与状态过滤、Evaluation 命名、NaN/异常不写 0 分、Bad Case 阈值与归因、产物字段、refusal 样本纳入及缺 reference 记 NaN；测试 MUST NOT 连接真实 Langfuse、后端、Milvus、数据库或模型，并保持现有测试的 `.env` 隔离与禁网约束。

#### Scenario: 测试不触网

- **WHEN** 运行完整测试套件
- **THEN** 所有新增评测测试仅使用 Fake 客户端与 Fake 数据，不发起任何网络或数据库连接

#### Scenario: 单框架路由测试

- **WHEN** 测试以 `mode=ragas` 注入 Fake 客户端运行评测
- **THEN** 断言只用 Ragas evaluator，且产物与报告不含 DeepEval 指标
