# Tasks

## 1. 前端证据截图

- [x] 1.1 编辑后批准：在 `frontend/e2e/interrupt.spec.ts` 中让 `mockChat` 对带 `decision` 的请求返回助手消息「运维方案保存成功」；点击「保存修改」后断言消息出现，截图到 `reports/e2e/interrupt-edit-approved.png`；验证：该用例通过且 PNG 存在。
- [x] 1.2 并行依次恢复：确认计划卡后截图 `reports/e2e/interrupt-parallel-after-first.png`（只剩澄清卡）；回答并提交澄清，断言第二次 `decision` 键为 `i-clarify`，截图 `reports/e2e/interrupt-parallel-after-second.png`（弹窗消失）；验证：该用例通过，两张 PNG 存在。
- [x] 1.3 刷新后 id：reload 后卡片重现时截图 `reports/e2e/interrupt-refreshed.png`，再提交并断言仍使用 `i-clarify`；验证：该用例通过且 PNG 存在。

## 2. 图级持久化测试

- [x] 2.1 新增 `agent-service/tests/test_interrupt_persistence.py`：用真实编译图 + `InMemorySaver` 跑到中断，调用 `ChatThreadService.get_chat_history` 断言返回同一中断 id；按 id 恢复后再次查询断言 `interrupt` 为 `None`；验证：`cd agent-service && .venv/bin/python -X utf8 -m pytest tests/test_interrupt_persistence.py -q` 通过，且不连接数据库或网络。

## 3. 验收

- [x] 3.1 运行 `cd frontend && npx playwright test e2e/interrupt.spec.ts`；验证：全部用例通过。
- [x] 3.2 检查四张新截图存在且非空；验证：`test -s` 对每张图返回 0。
- [x] 3.3 检查改动范围：只包含 `frontend/e2e/interrupt.spec.ts`、`agent-service/tests/test_interrupt_persistence.py`、四张截图与本 change 文档；验证：无产品代码改动。

## Workflow follow-up

- 用户确认截图后归档该 change。
- 归档前运行 `openspec validate 029-interrupt-evidence`。
