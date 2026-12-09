# Proposal

## Why

027 中断升级的三个验收点缺可追溯的界面或持久化证据：

- 「编辑后批准」只有前端断言 `action:'edit'` 与后端单独断言落库，`interrupt-edit.png` 拍在点击「保存修改」之前。
- 「并行两中断按 id 恢复」有后端图级测试，但前端用例只恢复第一张，截图只显示两张卡片并存。
- 「刷新后 id 仍在」依赖静态历史 mock，且刷新用例没有截图。

审计要求测试源码或截图内容能直接支撑结论，现有材料只能靠推理拼接。

## What Changes

- 扩展 `frontend/e2e/interrupt.spec.ts`，补三个动作后的界面证据：
  - 编辑后批准：mock 恢复请求返回助手消息「运维方案保存成功」；点击「保存修改」后断言消息出现，截图 `reports/e2e/interrupt-edit-approved.png`。
  - 并行依次恢复：确认第一张后截图 `reports/e2e/interrupt-parallel-after-first.png`（只剩澄清卡）；再回答并提交澄清，断言第二次 `decision` 键为 `i-clarify`，截图 `reports/e2e/interrupt-parallel-after-second.png`（弹窗消失）。
  - 刷新后 id：reload 后卡片重现时截图 `reports/e2e/interrupt-refreshed.png`；再次提交并断言仍使用 `i-clarify`。
- 新增 `agent-service/tests/test_interrupt_persistence.py`：用真实编译图 + `InMemorySaver` 跑到中断，调用 `ChatThreadService.get_chat_history` 断言返回同一中断 id；按 id 恢复后再次查询断言 `interrupt` 为 `None`。
- **不改**产品代码、接口与现有断言，只补测试与截图。

## Capabilities

### New Capabilities

无。本变更只补测试与证据，不改变系统运行时行为。

### Modified Capabilities

无。现有能力的 requirement 不变。

## Impact

- 修改：`frontend/e2e/interrupt.spec.ts`。
- 新增：`agent-service/tests/test_interrupt_persistence.py`、`reports/e2e/` 下 4 张截图。
- 不影响：前端运行时逻辑、后端接口、检索与评测。
