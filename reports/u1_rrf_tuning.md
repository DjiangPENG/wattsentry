# RRF 参数调优汇总

- 题库：`eval/questions.json`，40 题（32 可答 + 8 拒答）。
- baseline：默认 RRF（recall 30/30、sparse_weight 1.0、rrf_k 60）。
- P50/P90：40 题单题检索耗时（含可选重排）。
- 平均 chars：每题 top-5 父块正文总字符数的平均值。

| 组 | 只改 | hit@5 | P50/P90 | 平均 chars |
| --- | --- | --- | --- | --- |
| baseline | — | 32/32 | 917 / 1047 ms | 201 |
| recall60 | recall_k.dense 与 recall_k.sparse 同时 30→60 | 32/32 | 984 / 1156 ms | 201 |
| dense60 | 只改 recall_k.dense 30→60 | 32/32 | 936 / 1060 ms | 201 |
| sparse60 | 只改 recall_k.sparse 30→60 | 32/32 | 961 / 1094 ms | 202 |
| sparse0.5 | sparse_weight 1.0→0.5 | 32/32 | 917 / 1048 ms | 201 |
| sparse1.5 | sparse_weight 1.0→1.5 | 32/32 | 942 / 1099 ms | 201 |
| rrf20 | rrf_k 60→20 | 32/32 | 947 / 1063 ms | 201 |

## 按 rrf_channels 统计

单位：题数（32 道可答题）。三列之和 = 命中合计；命中合计 + 未命中 = 32；本表各组未命中均为 0。

| 组 | 只改 | 仅 dense 命中 | 仅 sparse 命中 | 两路都命中 | 命中合计 |
| --- | --- | ---: | ---: | ---: | ---: |
| baseline | — | 0 | 0 | 32 | 32 |
| recall60 | recall_k 两路 30→60 | 0 | 0 | 32 | 32 |
| dense60 | recall_k.dense 30→60 | 0 | 0 | 32 | 32 |
| sparse60 | recall_k.sparse 30→60 | 0 | 0 | 32 | 32 |
| sparse0.5 | sparse_weight 1.0→0.5 | 0 | 0 | 32 | 32 |
| sparse1.5 | sparse_weight 1.0→1.5 | 0 | 0 | 32 | 32 |
| rrf20 | rrf_k 60→20 | 0 | 0 | 32 | 32 |

结论：在这套 32 道可答题上，所有命中父块都同时被 dense 与稀疏路召回；没有“仅 dense 命中”或“仅 sparse 命中”的题。也就是说，第二路对 hit@5 没有提供任何唯一命中，当前调参只影响排序/耗时，不影响命中归属。
