# Proposal

## Why

`chat-trace-and-citations` 归档时只留下后端单测与手工验证，没有像 028/029 那样提供浏览器级证据。仓库中从未存在 `frontend/e2e/citation.spec.ts` 与 `reports/e2e/citation.png`，导致「思考过程 → 引用按钮 → 来源面板」这条链路没有可重复执行的验收用例，也没有可复查的界面快照。

## What Changes

- 新增 `frontend/e2e/citation.spec.ts`，用 Playwright 和已缓存的接口 mock 覆盖：
  - 思考过程区块展示意图识别与检索工具步骤，步骤可展开查看参数与返回内容；
  - 回答中的 `[1]`、`[2]` 渲染为可点击引用，点击后来源面板展示引用标识、文档名、章节、文档 ID 与原文；
  - 在面板打开时切换引用、关闭面板；
  - 未知引用标识保持纯文本；
  - 「打开文档」链接携带 thread、ref 与 section 上下文。
- 生成 `reports/e2e/citation.png`，作为引用面板与思考过程同屏的证据快照。
- 测试沿用现有 E2E 的 mock 方式，不依赖真实后端、数据库或模型。

## Capabilities

### New Capabilities

无。本 change 只补测试与证据，不改变系统行为，已在 `.openspec.yaml` 设置 `skip_specs: true`。

### Modified Capabilities

无。

## Impact

- 仅影响 `frontend/e2e/` 与 `reports/e2e/`。
- 不修改前后端实现、接口或依赖。
