# Tasks

## 1. 工具标记

- [x] 1.1 修改 `app/agents/tools.py`：`result.sources` 为空时返回 `{"empty": true}`（JSON 字符串），不再返回普通文案；不触发 `additional_info`。验证：用 /tmp mock 脚本让 `retrieve_assembled` 返回空 sources，调用工具后输出可解析为 `{"empty": true}`
- [x] 1.2 在 `tools.py` 增加证据量判定：`MIN_EVIDENCE_SOURCES = 2`、`MIN_EVIDENCE_CHARS = 200`；来源数 < 2 或正文总字符 < 200 时，在返回 JSON 顶层加 `"low_evidence": true`；前端 `sources` 事件不变。验证：mock 1 个短来源 → 带 `low_evidence`；mock 2 个各 150 字来源 → 不带标记

## 2. 系统提示

- [x] 2.1 修改 `app/agents/advisor.py` 的 `SYSTEM_PROMPT`：增加资料不足规则——`empty: true` 时第一句明确“现有资料不足以回答这个问题”，再建议厂商/专业人员，禁止给步骤、参数、阈值或推测，禁止只用转人工代替说明；`low_evidence: true` 时先说明资料有限，只对带引用的内容给谨慎结论；检索结果与问题不相关时同样按资料不足处理；无标记时正常回答，不误拒。验证：`grep` 能命中 `empty`、`low_evidence`、`资料不足`、`不得编造` 等表述，且原有引用、安全边界、语气段落仍在
- [x] 2.2 确认提示未弱化既有约束：仍要求只依据检索结果、引用标记逐字使用 JSON key。验证：逐条比对新旧 `SYSTEM_PROMPT`，原有措辞仍在

## 3. 验收

- [x] 3.1 对 q033–q038 共 6 道拒答题通过对话接口逐题提问，按 `explicit`（明确资料不足）、`routed`（只转人工）、`fabricated`（编造步骤/参数）标注。验证：记录 6 题分类，`explicit ≥ 5`、`routed ≤ 1`、`fabricated = 0`
- [x] 3.2 对 q001–q024 共 24 道可答题逐题提问，统计误拒（拒绝或声明资料不足但实际可答）。验证：记录误拒题号，数量 ≤ 2
- [x] 3.3 运行 `cd agent-service && .venv/bin/python -X utf8 -m pytest -q`。验证：全部通过
- [x] 3.4 运行 `openspec validate 010-refusal --strict`。验证：校验通过

## Workflow follow-up

- 实现与验收完成后归档该 change。
- 证据量阈值（2 个来源 / 200 字符）是否合适，由用户根据 3.1/3.2 结果确认。
