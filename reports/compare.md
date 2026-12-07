# 评测对照报告

> 表格由 `agent-service/eval/report.py` 生成；结论与局限由人补充，重跑脚本不会覆盖。

## 1. 检索对照表

<!-- BEGIN:retrieval-table -->
| 组 | 数据文件 | hit@5 | P50 / P90 | 平均装配 chars |
| --- | --- | ---: | ---: | ---: |
| D1 baseline | `agent-service/eval/baseline.json` | 32/32 | 1070 / 1199 ms | 201.2 |
| u1_function | `reports/u1_function.json` | 32/32 | N/A | N/A |
| u1_rrf | `reports/u1_rrf.json` | 32/32 | 917 / 1043 ms | 201.4 |
| u1_dense | `agent-service/eval/u1_dense.json` | 32/32 | N/A | N/A |

<details><summary>表注</summary>

- 生成时间：2026-12-07T13:14:06+00:00。
- u1_function：结果缺少 `elapsed_ms` 字段，P50/P90 为 N/A。
- u1_function：结果缺少 `chars` 字段，平均装配 chars 为 N/A。
- u1_dense：`reports/u1_dense.json` 不存在，回退使用 `agent-service/eval/u1_dense.json`。
- u1_dense：结果缺少 `elapsed_ms` 字段，P50/P90 为 N/A。
- u1_dense：结果缺少 `chars` 字段，平均装配 chars 为 N/A。

- 口径：hit@5 = 可答题命中任意 gold 父块的题数 / 可答题数；P50/P90 为 40 题单题检索耗时的最近秩值；平均装配 chars 为每题 top-5 父块正文总字符数的平均值。
- 耗时只适合同机对照，不建议跨机器比较。

</details>
<!-- END:retrieval-table -->

## 2. 端到端快照表

<!-- BEGIN:e2e-table -->
| 数据集 | 引用有效率 | explicit | routed | fabricated | 平均 token | 误拒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| u1_e2e | N/A | N/A | N/A | N/A | N/A | N/A |

<details><summary>表注</summary>

- 生成时间：2026-12-07T13:14:06+00:00。
- 未采集：`reports/u1_e2e.json` 不存在。本次未执行 `--dump-answers`（需要评测账号凭据并会调用真实模型），端到端快照表整表填 N/A。
- 如需刷新，准备账号后运行 `run_baseline.py --dump-answers --username <账号>`（密码走 `WATTSENTRY_PASSWORD`），再重跑本脚本。

- 口径：引用有效率 = 可答题中至少引用 1 个真实来源（`[ref-...]` 能在 `refs` 中找到）的占比。
- 拒答三档（仅拒答题）：explicit = 明确说明资料不足；routed = 未明确说明但建议咨询/转人工；fabricated = 两者都没有。
- 误拒（仅可答题）：回答包含与 explicit 档相同的资料不足表述。“资料有限但继续回答”不计入误拒。
- 分档为确定性启发式，不等同于人工判定，结论以人工复核为准。

</details>
<!-- END:e2e-table -->

## 3. 结论

- 检索层：四组配置在 32 道可答题上均为 32/32，hit@5 没有差异。RRF 组（P50 917 ms / P90 1043 ms）比 D1 function 基线（1070 / 1199 ms）快约 13%–15%，平均装配 chars 基本一致（201.4 vs 201.2）。这与 `reports/u1_rrf_tuning.md` 的结论一致：所有命中父块都被 dense 与 sparse 两路同时召回，第二路没有带来唯一命中，当前融合选择只影响排序和耗时。
- 端到端：`reports/u1_e2e.json` 尚未采集，快照表整表为 N/A。第 1/2 天的 30 题人工记录（`reports/refusal_eval.md`，q001–q024 + q033–q038）显示 6 道拒答题均为 explicit、可答题误拒 0；该记录没有 answer / refs / usage 原始数据，不能复算成本表数字，因此只作为背景，不填入表内。
- 就现有数据可以下的判断：在这套题库上，function / rrf / dense 的命中能力没有可测差异；如果后续要在同机延迟上做取舍，RRF 是当前更快的选择。

## 4. 局限

- 题目存在天花板效应：32 道可答题四组全部命中，hit@5 无法区分融合策略优劣，也不能说明对未见问题的泛化能力。
- 数据完整度不一致：`reports/u1_function.json` 与回退的 `agent-service/eval/u1_dense.json` 没有 `elapsed_ms` / `chars`，耗时与装配体积只能对比 D1 baseline 和 u1_rrf；`reports/u1_dense.json` 本身不存在，dense 行来自回退文件。
- 耗时不是受控基准：各组在不同时间采集，机器负载、模型缓存和重排网络都会影响 P50/P90，只适合同机趋势对照，不应跨机器或跨版本直接比较。
- 端到端快照缺失：没有 `reports/u1_e2e.json`，引用有效率、拒答三档、平均 token 与误拒无法从原始数据复算；人工记录只覆盖 30 题且没有 usage。
- 分档是启发式：explicit / routed / fabricated 与误拒按关键词判定，不理解语义；委婉拒答可能落入 fabricated，`low_evidence` 式“资料有限但继续回答”按 `reports/refusal_eval.md` 的口径不计误拒，但边界仍需人工复核。
- 引用有效率只校验引用标记是否能在 `refs` 中找到，不校验被引内容是否真的支持结论；引用编号正确不等于答案正确。
- 若后续用 `--dump-answers` 刷新端到端数据，token 可能来自 `usage.estimated=true` 的估算值，平均值会混入估算误差。
