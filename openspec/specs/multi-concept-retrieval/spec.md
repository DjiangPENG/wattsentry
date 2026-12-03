# multi-concept-retrieval Specification

## Purpose

把一句包含多个概念的查询拆成可检索片段，并发取证并保证每个概念至少一条结果进入最终 top-k，同时保持单 query 检索行为不变。

## Requirements

### Requirement: 查询概念拆分

系统 SHALL 按 `；`、`;`、`，`、`,`、`/`、`／` 拆分查询；片段去空白后长度必须 ≥2 字且不以“这”开头；过滤后少于 2 个片段 MUST NOT 拆分，多于 8 个片段 MUST 放弃拆分并回退为原 query。

#### Scenario: 按分隔符拆分

- **WHEN** 查询为“检查冷却液；检查风扇，检查滤网”
- **THEN** 得到三个概念片段，分别用于后续检索

#### Scenario: 过滤过短或指代片段

- **WHEN** 拆分结果包含单字片段或以“这”开头的片段
- **THEN** 这些片段被丢弃，不参与检索

#### Scenario: 有效片段不足或过多

- **WHEN** 过滤后只剩 1 个片段，或多于 8 个片段
- **THEN** 不拆分，按原 query 走单 query 检索

#### Scenario: 没有分隔符

- **WHEN** 查询中不含任何分隔符
- **THEN** 回退为单 query 检索，结果与现有行为一致

### Requirement: 并发子查询与去重合并

每个概念片段 SHALL 各自检索，并 MUST 并发执行；所有结果按 `(doc_id, parent_id)` 去重合并，同一父块只保留一次。单个概念失败 MUST NOT 中止其他概念，全部失败时才向上抛出异常。

#### Scenario: 概念结果重叠

- **WHEN** 两个概念片段检索到同一个 `(doc_id, parent_id)`
- **THEN** 合并结果中该父块只出现一次

#### Scenario: 单个概念检索失败

- **WHEN** 其中一个概念片段检索抛出异常、其他概念正常返回
- **THEN** 仍返回其他概念的结果，并标记发生过降级

#### Scenario: 子查询并发执行

- **WHEN** 一次多概念检索包含至少两个概念
- **THEN** 两个子查询的执行区间重叠，而不是串行等待

### Requirement: 概念保底 top-k

当某个概念有检索结果且 `k` 不小于有结果的概念数时，最终 top-k SHALL 至少包含该概念的一条结果；候选池 MUST 设置上限，且保底结果 MUST 在统一重排后仍进入最终 top-k。

#### Scenario: 概念结果在统一重排中靠后

- **WHEN** 某概念的最佳结果在统一重排中排名低于其他概念的候选
- **THEN** 该概念仍有一条结果进入最终 top-k

#### Scenario: 候选池超限

- **WHEN** 各概念返回的候选总数超过上限
- **THEN** 合并池按概念交错截断到上限，统一重排只处理截断后的候选

#### Scenario: k 小于有结果的概念数

- **WHEN** `k` 小于有结果的概念数量
- **THEN** 按概念顺序取前 `k` 个概念各一条，无法覆盖的概念不影响请求成功

### Requirement: 原 query 统一重排

合并后的候选 SHALL 用原始 query 统一重排；重排关闭或调用失败时 MUST 保持合并顺序，且不得破坏概念保底结果。

#### Scenario: 重排使用原 query

- **WHEN** 多概念检索完成合并
- **THEN** 重排请求的 query 是用户原始问题，而不是某个概念片段

#### Scenario: 重排不可用

- **WHEN** 重排被关闭、缺少凭据或调用失败
- **THEN** 返回合并顺序的结果，概念保底仍然生效

### Requirement: 并发工具调用

同一 assistant 消息中的多个检索工具调用 SHALL 并发执行；当一条消息包含至少两个检索 tool_calls 时，至少两个调用的执行区间 MUST 重叠，且共享检索运行时 MUST NOT 用全局锁串行化已初始化后的调用。

#### Scenario: 两个检索 tool_calls 并发

- **WHEN** 一条 assistant 消息同时包含两个 `retrieve_document_chunks` 调用
- **THEN** 两个调用并发执行，最大并发数不低于 2

#### Scenario: 初始化锁不影响已初始化调用

- **WHEN** 检索运行时已经初始化，多个检索调用同时进入
- **THEN** 调用在初始化锁之外执行，不被串行化
