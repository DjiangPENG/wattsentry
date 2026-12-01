# Design

## Context

- [tools.py](../../../agent-service/app/agents/tools.py) 目前空结果显示普通文案“没有查询到相关运维文档。”，有结果时直接返回装配 JSON；[advisor.py](../../../agent-service/app/agents/advisor.py) 的系统提示只有“没有相关条目时如实说明”，没有区分空结果与低证据。
- 008-assembly 的 `AssemblyResult` 提供 `sources`（每条含 `content`）与 `tokens`，但没有检索分；本次不改装配，因此低证据用“证据量”判定。
- 需求中的 `rano_advisor.py` 已改名为 `advisor.py`。动机见 proposal.md。

## Goals / Non-Goals

**Goals:**

- 空结果与低证据都有明确、机器可读的标记。
- 提示词要求先说明资料不足，再决定是否转专业人员；不编造。
- 证据充分的问题不被误拒。

**Non-Goals:**

- 不做意图路由、关键词规则、分类器或独立规则引擎。
- 不改检索/融合/装配、索引、接口或配置。
- 不新增评测脚本；验收用 30 题的对话记录人工/评委标注。

## Decisions

1. **空结果标记。**
   `result.sources` 为空时返回 `json.dumps({"empty": True}, ensure_ascii=False)`；不触发 `additional_info`。模型看到 `empty` 就知道没有证据，提示词要求先显式说明资料不足。

2. **低证据用证据量，不用检索分。**
   常量 `MIN_EVIDENCE_SOURCES = 2`、`MIN_EVIDENCE_CHARS = 200`；当来源数少于 2 或正文总字符少于 200 时，在装配 JSON 顶层加 `"low_evidence": true`。理由：当前 `AssemblyResult` 不含分数，改装配会超出“只动 tools/advisor”的边界。阈值写死在 tools.py，便于后续调整。

3. **标记只加在模型侧 JSON。**
   前端 `additional_info.data` 仍只包含 `sources`，不带 `empty`/`low_evidence`；避免前端来源卡片出现控制字段。低证据时先 `json.loads(result.text)`，加字段后紧凑重序列化；新增字段约几个 token，远小于 008 的 2048 预留。

4. **提示词分两种资料不足。**
   - `empty: true`：第一句必须明确“现有资料不足以回答这个问题”，再建议厂商/专业人员；禁止给步骤、参数、阈值或推测；禁止只用“转人工”代替说明。
   - `low_evidence: true`：先说明资料有限，只对带引用的内容给谨慎结论；不得补全缺失细节。
   - 无标记：按现有规则正常回答，不得过度保守。

5. **验收方式。**
   从 `eval/questions.json` 取 q033–q038（6 道拒答）与 q001–q024（24 道可答），通过对话接口逐题提问，按 `explicit` / `routed` / `fabricated` / 误拒 四类标注；拒答题要求 explicit ≥5、routed ≤1、fabricated 0，可答题误拒 ≤2。

## Risks / Trade-offs

- [证据量阈值过严导致误标 low_evidence] → low_evidence 只要求谨慎回答，不强制拒答；可答题误拒单独验收。
- [提示词过强导致可答题误拒] → 明确“有证据时正常回答”，并用 24 题误拒 ≤2 兜底。
- [模型仍可能凭常识补全] → 提示词重复“不得编造”，验收统计 fabricated = 0。
- [标记增加 token] → 只加布尔字段，远低于 2048 预留。

## Migration Plan

- 无数据/索引迁移。
- 回滚：还原 `tools.py` 与 `advisor.py` 两处文本。
