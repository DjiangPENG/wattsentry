# retrieval-assembly Specification

## Purpose

定义检索结果进入模型上下文前的去重、排序、来源行、token 预算与按 token 边界截断行为，保证上下文不超预算且每个结果都可追溯。

## Requirements

### Requirement: 父块去重

装配 SHALL 按 `(doc_id, parent_id)` 去重，同一父块在最终上下文中只出现一次。

#### Scenario: 重复父块只保留一次

- **WHEN** 检索结果中同一 `(doc_id, parent_id)` 出现两次
- **THEN** 装配结果只包含该父块一次，来源行也只出现一次

### Requirement: 融合分排序

存在融合分时，装配 SHALL 按 `rrf_score` 降序排列；没有融合分时 MUST 保持检索返回顺序。

#### Scenario: rrf 结果按分降序

- **WHEN** 多个父块都带有 `rrf_score`
- **THEN** 装配顺序按 `rrf_score` 从高到低

#### Scenario: function 结果保持原顺序

- **WHEN** 父块没有 `rrf_score`
- **THEN** 装配顺序与检索返回顺序一致

### Requirement: 来源行完整

每个进入上下文的父块 SHALL 带有来源行，且模型侧仍是 `ref-xxx` 键的 JSON；条目 MUST 包含 `source` 字段。

#### Scenario: 每条结果都有来源行

- **WHEN** 一个父块被装配进上下文
- **THEN** 其 JSON 条目包含形如 `[ref-xxx-001] 文档 …` 的 `source` 字段

#### Scenario: 截断仍保留来源行

- **WHEN** 父块正文被截断
- **THEN** 该条目仍保留完整来源行，并带有截断标记

### Requirement: Token 预算

装配 SHALL 使用 Qwen tokenizer 计数，预算为 `max_tokens - reserve_tokens`，缺省为 32768 - 2048；计数 MUST 包含来源行与 JSON 结构，最终结果 MUST NOT 超过 `max_tokens`。

#### Scenario: 预算内正常装配

- **WHEN** 所有父块与来源行的 token 数不超过预算
- **THEN** 全部结果进入上下文，且计数不超过预算

#### Scenario: 超出预算时截断

- **WHEN** 追加一个父块会超过预算
- **THEN** 该父块正文按 token 边界截断，最终计数仍不超过预算

### Requirement: 按 token 边界截断

截断 SHALL 发生在完整 token 边界，不能截断半个 token；MUST 重新计数确认结果不超预算。若连来源行都放不下，该父块 MUST 被跳过。

#### Scenario: 截断结果仍是合法文本

- **WHEN** 某父块正文被截断
- **THEN** 截断后的正文可正常解码，且重新计数不超过预算

#### Scenario: 放不下来源行则跳过

- **WHEN** 剩余预算不足以容纳来源行与最小条目
- **THEN** 该父块不进入上下文

### Requirement: 工具装配调用

检索工具 SHALL 返回装配后的 JSON 文本，并把同一装配结果的 `sources` 作为前端来源事件；原 `retrieve` 返回结构 MUST 保持不变。

#### Scenario: 工具返回装配文本

- **WHEN** 用户触发文档检索
- **THEN** 模型收到装配后的 JSON，前端收到与之一致的 `sources`

#### Scenario: 评测路径不受影响

- **WHEN** 评测调用原 `retrieve`
- **THEN** 仍返回父块列表，不经过装配
