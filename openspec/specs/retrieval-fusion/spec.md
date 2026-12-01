# retrieval-fusion Specification

## Purpose

定义储能文档检索的两路独立召回、父块折叠、加权 RRF 融合、失败回退与可选重排行为，使融合结果可解释、可评测、可配置，并在单路失败时稳定降级。

## Requirements

### Requirement: 两路独立召回

rrf 模式下，系统 SHALL 通过 `recall_dense` 与 `recall_sparse` 分别只查询本路字段，不使用 reranker，并把调用方传入的 `expr` 原样透传；每路召回条数 SHALL 读取 `rag.recall_k.<通道>`，缺省为 30。

#### Scenario: 各路只查本路字段

- **WHEN** 以 rrf 模式检索且稀疏通道开启
- **THEN** dense 请求只带 `anns_field="dense"`，稀疏请求只带 `anns_field="sparse"`，且两路都不带 reranker

#### Scenario: 召回条数与表达式来自配置

- **WHEN** `rag.recall_k.dense=10` 且调用方传入 `doc_id == 105`
- **THEN** dense 请求的 limit 为 10，过滤表达式原样为 `doc_id == 105`

### Requirement: 父块折叠

系统 SHALL 按 `(doc_id, parent_id)` 把同一路的子块折叠为父块；同一父块在同一路命中多个子块时，只保留最小名次。

#### Scenario: 同路多子块取最小名次

- **WHEN** 同一父块在 dense 结果中以第 0 和第 3 个名次各出现一次
- **THEN** 折叠后该父块只保留一次，dense 名次为 0

#### Scenario: 两路父块合并

- **WHEN** 同一 `(doc_id, parent_id)` 同时出现在 dense 与稀疏结果中
- **THEN** 融合结果中该父块只出现一次，两路贡献合并计分

### Requirement: 加权 RRF

系统 SHALL 按 `score = Σ weight_channel / (k + rank_channel + 1)` 计算融合分数，其中 `rank` 从 0 开始，`k` 读取 `rag.rrf_k`（默认 60）；结果 MUST 按 `(-score, key)` 排序。每条结果 SHALL 记录 `rrf_channels`（对外名次从 1 开始，未命中通道不写）。

#### Scenario: 分数按 rank 0 计算

- **WHEN** 某父块在 dense 中名次为 0、权重为 1.0、`rrf_k=60`
- **THEN** 该路贡献为 `1.0 / (60 + 0 + 1)`

#### Scenario: 同分稳定排序

- **WHEN** 两个父块的融合分数相同
- **THEN** 结果按 `(doc_id, parent_id)` 稳定排序，多次运行顺序一致

#### Scenario: 未命中通道不写名次

- **WHEN** 某父块只在 dense 结果中出现
- **THEN** 其 `rrf_channels` 只含 dense 条目

### Requirement: 通道开关与权重

稀疏通道关闭时系统 MUST NOT 发出稀疏请求；某路权重为 0 时系统 SHALL 仍发出该路请求，但 MUST NOT 把该路计入分数；所有通道权重为 0 时结果为空。

#### Scenario: 关闭稀疏通道不发请求

- **WHEN** `rag.rrf_sparse_enabled=false`
- **THEN** 只发出 dense 请求，不发出稀疏请求

#### Scenario: 权重 0 仍发请求

- **WHEN** `rag.rrf_sparse_weight=0`
- **THEN** 稀疏请求照常发出，但其命中不贡献分数

### Requirement: 单路失败回退

任一路检索抛出异常时，系统 SHALL 继续使用另一路结果，并在结果容器上标记 `fallback=true` 与 `failed_channel`；MUST NOT 向调用方抛出该异常。

#### Scenario: 稀疏路异常

- **WHEN** 稀疏请求抛出异常、dense 正常返回
- **THEN** 调用方收到 dense 结果，`fallback=true`、`failed_channel="sparse"`

#### Scenario: dense 路异常

- **WHEN** dense 请求抛出异常、稀疏正常返回
- **THEN** 调用方收到稀疏结果，`fallback=true`、`failed_channel="dense"`

### Requirement: 可选重排

RRF 融合后系统 SHALL 可选择重排，默认开启；重排 MUST 复用项目已有的模型与 API 配置且不新增依赖。重排关闭或调用失败时，结果 SHALL 保持 RRF 顺序。

#### Scenario: 重排失败退回 RRF 顺序

- **WHEN** 重排调用失败
- **THEN** 返回的仍是 RRF 顺序的结果，不抛异常

#### Scenario: 关闭重排

- **WHEN** 重排开关关闭
- **THEN** 不调用重排模型，直接返回 RRF 顺序

### Requirement: 参数优先级

检索与评测参数 SHALL 按“命令行 > 配置 > 代码默认”解析；更具体的命令行参数 SHALL 覆盖通用参数。

#### Scenario: 专用召回条数覆盖通用值

- **WHEN** 同时传入 `--recall-k 10` 与 `--recall-k-sparse 20`
- **THEN** sparse 路使用 20，dense 路使用 10

#### Scenario: 未传命令行时读配置

- **WHEN** 未传 `--rrf-k`
- **THEN** 使用 `rag.rrf_k`；配置缺失时使用代码默认 60

### Requirement: 默认模式与评测一致性

检索 SHALL 默认保持 function 模式；只有显式选择 rrf 时才进入融合路径。function 模式的逐题 top-5 父块 MUST 与 D1 基线一致，rrf 模式的 hit@5 MUST NOT 低于 D1。

#### Scenario: 默认仍走 function

- **WHEN** 未显式指定 rrf
- **THEN** 系统使用现有 function 检索路径，逐题结果与 D1 一致

#### Scenario: rrf 命中不低于 D1

- **WHEN** 以 rrf 模式运行 32 道可答题评测
- **THEN** hit@5 不低于 D1 的 32/32
