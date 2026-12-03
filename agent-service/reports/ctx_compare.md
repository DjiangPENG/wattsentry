# Context compaction drill

- Production trigger: ('fraction', 0.85)
- Production keep: ('fraction', 0.1)
- Production trim_tokens_to_summarize: None
- Drill trigger: ('tokens', 50000)
- Drill keep: ('messages', 6)
- Rounds: 20
- Tokens before: 90510
- Summary triggered: True
- Cutoff index: 34
- Messages summarized: 34
- Messages kept: 6
- Tokens after: 13613
- Summary retains: [ref-a1b2-001] MML ADD CELL: 指标 接通率 网元 gNB-001 用户约束 保持功率不超过20kW
- Manual compact low watermark: rejected (Nothing to compact yet)
- Manual compact high watermark: succeeded; _summarization_event present
- Original messages retained: 40
- 20k tool result preview: head 5 lines + tail 5 lines; full content on disk
