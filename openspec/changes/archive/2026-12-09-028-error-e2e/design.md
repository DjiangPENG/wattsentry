# Design

## Context

动机见 `proposal.md`。与实现相关的现状约束：

- `frontend/playwright.config.ts` 的 `testDir` 是 `./e2e`，`baseURL` 是 `http://127.0.0.1:4173`，`webServer` 执行 `npm run build && npm run preview`。027 文档里写的「Vite dev server / 5173」与实现不一致，本变更沿用 4173，不回退。
- 现有 spec 的 mock 模式是：先注册 `**/api/v1/**` 的 404 兜底，再注册具体路由（见 `frontend/e2e/interrupt.spec.ts`）。Playwright 后注册的路由优先。
- `frontend/src/api.ts` 对非 2xx 响应解析统一错误信封，优先使用 `message`；`streamChat` 抛出 `ApiError`；`AdvisorPage` 的 catch 分支把提示写入 `.chat-alert`（`role="alert"`）。
- 本变更不改产品代码。

## Goals / Non-Goals

**Goals:**

- 用一条确定性 E2E 证明：`POST /api/v1/chat` 返回 500 时，顾问页骨架仍在、错误提示可见、输入框仍可用。
- 产出审计期望的截图 `reports/e2e/error.png`。

**Non-Goals:**

- 不引入全局 ErrorBoundary，不覆盖渲染期异常导致的白屏。
- 不覆盖所有接口的 500；只测发送消息这一条关键链路（文档选择器 500 已有用例）。
- 不改回 dev server 5173。

## Decisions

1. **mock `POST /api/v1/chat` 返回 500 统一信封**，`message` 为「服务异常，请稍后重试」。
   - 备选：SSE `event: error`（HTTP 200 流内错误）。它是另一条代码路径，留待后续用例；本次只覆盖 HTTP 500。
2. **路由注册顺序固定为**：404 兜底 → `auth/csrf` → `auth/me` → `chat-threads` → `chat-threads/*/messages` → `**/api/v1/chat` 500。与现有 spec 保持一致，避免 500 路由被兜底吞掉。
3. **断言使用业务骨架而非 `#root` 非空**：`.advisor-page` 可见、`.chat-alert` 匹配 `/错误|失败|重试/`、`.chat-composer textarea` 可用。AntD 弹窗挂在 body 上，单看 `#root` 可能错过真实状态。
4. **截图在错误提示出现后保存**到 `reports/e2e/error.png`，与审计命名一致。
5. **沿用 `vite preview` 4173**：构建产物更接近部署状态，且避免 dev server HMR 在测试中途刷新造成的不稳定。

## Risks / Trade-offs

- [后端错误文案将来变化] → 断言用正则而非完整字符串；mock 自身提供文案。
- [提示异步出现导致早期断言失败] → 用 Playwright web-first 断言（`expect(...).toContainText`）等待。
- [4173 端口被占用] → `--strictPort` 会快速失败，运行前确认端口空闲。
- [WSL 缺少 Playwright 系统库] → 沿用现有浏览器依赖目录；必要时通过 `LD_LIBRARY_PATH` 与 `FONTCONFIG_FILE` 指向已解压的依赖。
