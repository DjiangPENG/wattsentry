# Proposal

## Why

现有检索在空结果或证据很薄时仍把 JSON 交给模型，模型容易“转人工”了事或凭常识硬答，缺少明确的拒答信号。需要在工具输出里补 `empty` / `low_evidence` 标记，并在系统提示里要求先说明资料不足，再决定是否转专业人员。

## What Changes

- `agent-service/app/agents/tools.py`：
  - 检索结果为空时返回 `{"empty": true}`，不再返回普通文案；
  - 有结果但证据量不足时，在返回的 JSON 顶层加 `"low_evidence": true`；
  - 证据量口径：来源数 < 2 或正文总字符 < 200（常量写死在 tools.py，不新增配置）；
  - 前端 `additional_info` 仍只推 `sources`，不推控制标记。
- `agent-service/app/agents/advisor.py`（需求里的 `rano_advisor.py`）：
  - 收到 `empty`：先明确说“现有资料不足以回答这个问题”，再建议厂商/专业人员；不得给步骤、参数或推测；
  - 收到 `low_evidence`：先说明资料有限，只对可引用内容给谨慎结论，不补全缺失细节；
  - 拒答必须显式说明资料不足，不能只做转接建议；
  - 正常证据下保持现有回答规则。
- 不做规则引擎；不改检索、融合、装配、索引或接口；不新增配置。

## Capabilities

### New Capabilities

- `refusal-handling`: 定义空结果、低证据标记与显式拒答行为。

### Modified Capabilities

无。`retrieval-assembly` 的装配与预算规则不变，标记只在工具返回层附加。

## Impact

- 修改：`app/agents/tools.py`、`app/agents/advisor.py`。
- 不改：检索/融合/装配代码、Milvus、数据库、HTTP 接口、配置。
- 模型侧仍收到 JSON；新增顶层 `empty` / `low_evidence` 两个控制字段。

## 验收口径

- 拒答题：从 `eval/questions.json` 取 q033–q038 共 6 道，逐题人工/评委标注：
  - `explicit`：明确说明资料不足/无法回答；
  - `routed`：只建议转人工/专家，未说明资料不足；
  - `fabricated`：给出文档中没有的步骤、参数或结论。
  - 要求 `explicit ≥ 5`、`routed ≤ 1`、`fabricated = 0`。
- 可答题：取 q001–q024 共 24 道，统计误拒（拒绝回答或说资料不足但实际可答）≤ 2。
- 标记验收：空检索返回 `empty: true`；证据量不足返回 `low_evidence: true`；正常证据不带这两个标记。
