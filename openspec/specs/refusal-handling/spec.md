# refusal-handling Specification

## Purpose

定义检索为空或证据不足时的标记与拒答行为，使助手明确说明资料不足、不凭常识硬答，同时不影响证据充分的问题。

## Requirements

### Requirement: 空结果标记

检索没有返回任何父块时，工具 SHALL 返回 `{"empty": true}`，且 MUST NOT 让模型收到可被当作证据的内容。

#### Scenario: 空检索返回 empty

- **WHEN** 检索结果为空
- **THEN** 模型收到含 `empty: true` 的 JSON，而不是普通文本或空对象

### Requirement: 低证据标记

有检索结果但来源数少于 2 或正文总字符少于 200 时，工具 SHALL 在返回 JSON 的顶层标记 `low_evidence: true`；证据充分时 MUST NOT 添加该字段。

#### Scenario: 证据不足带标记

- **WHEN** 只召回到 1 个父块，或所有父块正文合计不足 200 字符
- **THEN** 模型收到的 JSON 顶层包含 `low_evidence: true`

#### Scenario: 证据充分不标记

- **WHEN** 召回到 2 个及以上父块且正文合计不少于 200 字符
- **THEN** 返回 JSON 不含 `low_evidence` 字段

### Requirement: 显式拒答

收到 `empty: true` 时，助手 SHALL 先用明确语句说明现有资料不足以回答，再建议咨询厂商或专业人员；MUST NOT 给出文档中没有的步骤、参数、阈值或结论，也 MUST NOT 只用“转人工”代替资料不足说明。

#### Scenario: 空结果显式说明资料不足

- **WHEN** 工具返回 `empty: true`
- **THEN** 回答第一段明确写出“现有资料不足以回答”之类表述，再给出转专业人员的建议

#### Scenario: 不编造缺失内容

- **WHEN** 资料不足且用户要求具体步骤或参数
- **THEN** 回答不提供未在文档中出现的步骤或数值

### Requirement: 低证据谨慎回答

收到 `low_evidence: true` 时，助手 SHALL 先说明资料有限，只对带有引用的内容给出谨慎结论；MUST NOT 补全文档中没有的细节。

#### Scenario: 低证据先声明再回答

- **WHEN** 工具返回 `low_evidence: true`
- **THEN** 回答先说明证据有限，再仅依据已返回的来源给出结论

### Requirement: 可答题不误拒

证据充分时，助手 SHALL 正常回答，不得因过度保守而拒绝或声称资料不足。

#### Scenario: 正常证据照常回答

- **WHEN** 检索返回多个来源且没有 `empty` / `low_evidence` 标记
- **THEN** 助手按现有规则给出带引用的回答，不声明资料不足
