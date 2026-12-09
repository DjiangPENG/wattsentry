# Tasks

## 1. 引用链路 E2E

- [x] 1.1 在 `frontend/e2e/citation.spec.ts` 中建立 mock：404 兜底、`auth/csrf`、`auth/me`、`chat-threads`、`chat-threads/*/messages`，历史消息包含两条来源与意图/检索两类 trace；验证：`npx playwright test e2e/citation.spec.ts` 能加载顾问页并显示历史回答
- [x] 1.2 实现「思考过程 + 来源面板」用例：断言意图识别与检索步骤、点击 `[1]` 打开面板、面板展示引用标识/文档名/章节/文档 ID/原文、点击 `[2]` 切换、关闭面板、打开文档链接带 thread/ref/section；验证：该用例通过并在面板可见后生成 `reports/e2e/citation.png`
- [x] 1.3 实现「未知引用保持纯文本」用例：回答包含不在来源集合中的 `[ref-999]`；验证：该用例通过，未知标记不生成额外的 `.source-citation` 按钮

## 2. 回归验证

- [x] 2.1 运行 `npx playwright test` 全量 E2E；验证：所有用例通过，原有 document-reader / interrupt / error 用例无回归
- [x] 2.2 检查 `reports/e2e/citation.png` 已生成且非空；验证：文件存在，画面同时包含思考过程与来源面板

## Workflow follow-up

- 实现完成后运行 `openspec validate 031-citation-e2e-evidence --strict` 并归档该 change。
