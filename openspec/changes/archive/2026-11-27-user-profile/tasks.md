# Tasks

## 1. 后端资料模型与查询

- [x] 1.1 新增 `app/modules/profile/schemas.py`，定义 `ProfileResponse`（含 `stats` 与 `recentThreads`）、`UpdateProfileRequest`（displayName/email 校验、邮箱小写化）、`ChangePasswordRequest`（新密码 8–128 位）；验证：`cd agent-service && .venv/bin/python -c "from app.modules.profile import schemas"` 无报错，且空显示名、短密码构造时抛校验错误
- [x] 1.2 新增 `app/modules/profile/repository.py`，实现按用户读取资料、统计 `chat_threads` 与 `ops_plans` 计数、查询最近 5 条会话、邮箱唯一性查询与资料更新；验证：在本地数据库上执行一次查询脚本，确认计数与最近会话结果和 `SELECT ... WHERE user_id = ...` 一致

## 2. 后端资料接口

- [x] 2.1 新增 `app/modules/profile/router.py` 并注册到 `app/main.py`：`GET /api/v1/profile` 返回资料、统计和最近会话；验证：登录后 `curl -b cookies http://127.0.0.1:8300/api/v1/profile` 返回 200 且字段完整，未登录返回 401
- [x] 2.2 实现 `PATCH /api/v1/profile`：只接受显示名与邮箱，邮箱冲突返回 409，用户名保持不变，写请求经 `require_csrf`；验证：带 CSRF 头修改显示名后 `GET /auth/me` 返回新值；重复邮箱返回 409；缺少 `X-CSRF-Token` 返回 403；请求体带 `username` 后用户名不变
- [x] 2.3 实现 `POST /api/v1/profile/password`：校验当前密码、更新哈希并续期当前会话 Cookie；验证：修改成功后旧密码登录返回 401、新密码登录返回 200；错误当前密码返回 400/401 且旧密码仍可登录；短新密码返回 422
- [x] 2.4 验证用户边界：携带指向其他用户的 `x-user-id` 请求 `GET /api/v1/profile` 仍返回 Cookie 用户资料；未登录请求写接口返回 401

## 3. 前端接口与类型

- [x] 3.1 在 `frontend/src/types.ts` 增加 `ProfileSummary`、`RecentThread`、`ProfileStats` 类型，字段与后端响应一致；验证：`cd frontend && npm run build` 通过类型检查
- [x] 3.2 在 `frontend/src/api.ts` 增加 `getProfile`、`updateProfile`、`changePassword`，复用现有 `request` 以自动携带 Cookie 与 CSRF；验证：构建通过，且三个方法分别指向 `/profile`、`PATCH /profile`、`/profile/password`

## 4. 前端用户中心与入口

- [x] 4.1 新增 `frontend/src/UserCenterPage.tsx`：左侧菜单切换「我的主页 / 个人中心」，主页展示问候、资料摘要、会话数/方案数、最近会话与快捷入口，个人中心提供显示名/邮箱表单和改密表单；验证：浏览器登录后访问 `/me`，两个栏目均可加载并正确展示数据
- [x] 4.2 在 `frontend/src/App.tsx` 增加 `/me` 与 `/me/settings` 路由，未登录访问时弹出登录并在成功后回到目标路径；验证：退出后直接访问 `/me` 出现登录入口，登录后落在 `/me` 而非首页
- [x] 4.3 将 `frontend/src/HomePage.tsx` 用户区域改为下拉菜单（我的主页 / 个人中心 / 退出登录），保存资料后通过 `onSessionUpdate` 回写 App 会话；验证：修改显示名后同一页面头部立即显示新名称
- [x] 4.4 为 `frontend/src/AdvisorPage.tsx` 增加可选 `initialThreadId`，用户中心点击最近会话导航到 `/advisor?thread=<id>` 并打开对应历史；验证：点击最近会话后助手页显示该会话消息，刷新后仍定位同一会话
- [x] 4.5 在 `frontend/src/styles.css` 补充用户中心布局与响应式样式，沿用现有配色与圆角；验证：在窄屏（约 768px 以下）下菜单与表单不溢出，`npm run build` 通过

## 5. 集成验证

- [ ] 5.1 端到端走查：注册新用户 → 空看板显示 0 会话/0 方案 → 创建一次对话 → 主页统计与最近会话更新 → 修改显示名/邮箱 → 修改密码 → 用新密码重新登录；验证：全流程无报错，各页面数据一致
- [ ] 5.2 回归现有功能：文档列表、登录/注册、CSRF 拒绝、会话隔离、助手流式对话仍正常；验证：`cd frontend && npm run build` 通过，浏览器抽查上述路径无回归

## Workflow follow-up

- 实现完成后运行 `openspec validate user-profile --strict` 并归档该 change。
