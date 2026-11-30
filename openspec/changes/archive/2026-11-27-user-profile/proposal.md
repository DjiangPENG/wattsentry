# Proposal

## Why

登录用户目前只有注册时填写的信息，登录后无法查看个人使用情况，也无法自助修改显示名、邮箱或密码。补上「我的主页」和「个人中心」后，用户能在一个入口查看自己的会话/方案概况并维护账号信息，减少对管理员或数据库操作的依赖。

## What Changes

- 新增「我的主页」：展示当前用户的资料摘要、会话数、方案数、加入时间、最近登录时间和最近 5 条会话，支持从最近会话继续对话或跳转助手。
- 新增「个人中心」：允许修改显示名和邮箱，以及在校验当前密码后修改密码；用户名只读。
- 新增后端资料接口：`GET /api/v1/profile`、`PATCH /api/v1/profile`、`POST /api/v1/profile/password`，身份仅来自会话 Cookie，写操作受 CSRF 保护。
- 前端新增 `/me` 用户中心页面，头部用户区域改为下拉菜单（我的主页 / 个人中心 / 退出登录），未登录访问时引导登录后回到原页面。
- 不新增数据库表或字段，统计直接读取现有 `users`、`chat_threads`、`ops_plans`。

## Capabilities

### New Capabilities

- `user-profile`: 当前用户查看个人数据看板、修改显示名与邮箱、校验旧密码后修改密码的行为约定。

### Modified Capabilities

<!-- 无：现有 user-auth 与 user-isolation 的需求不变，新接口沿用同一会话与隔离规则。 -->

## Impact

- 后端：新增 `agent-service/app/modules/profile/`（schemas、repository、router），并在 `app/main.py` 注册路由；复用 `auth` 模块的 `get_current_user` 与 `require_csrf`。
- 前端：`frontend/src/App.tsx` 增加 `/me` 路由；新增 `UserCenterPage.tsx`；`HomePage.tsx` 用户区改为下拉；`AdvisorPage.tsx` 顶栏用户名可进入用户中心；`types.ts` 与 `api.ts` 增加资料类型与请求方法；`styles.css` 增加页面样式。
- 接口：新增 3 个 `/api/v1/profile` 接口，不修改现有接口契约。
- 数据：不新增表/字段；统计查询现有 `chat_threads`、`ops_plans`。
- 明确不做：头像上传、邮箱验证、对外公开主页、账号注销、其他设备强制下线。
