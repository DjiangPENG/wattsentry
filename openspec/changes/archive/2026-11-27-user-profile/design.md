# Design

## Context

参见 proposal.md 的 Why。当前约束：

- 后端为 FastAPI + SQLAlchemy async，模块按 `app/modules/<domain>/` 组织，认证在 `app/modules/auth/`，已提供 `get_current_user`、`require_csrf`、`UserRepository`。
- `users` 表已有 `display_name`、`email`、`password_hash`、`role`、`last_login_at`、`created_at`，无需新增字段。
- `chat_threads(user_id, updated_at)` 与 `ops_plans(user_id, updated_at)` 均已有用户维度索引，可直接用于统计。
- 前端没有路由库，[App.tsx](../../../frontend/src/App.tsx) 通过 `window.location.pathname` + `popstate` 手写路由；会话由 App 统一持有并通过 props 下发。
- 用户身份只来自 HttpOnly 会话 Cookie，写请求需要 CSRF 头。

## Goals / Non-Goals

**Goals:**

- 以最小新增面实现个人数据看板与资料维护，复用现有认证、CSRF、用户模型。
- 保持前端现有路由与状态管理模式，不引入路由库或全局状态库。
- 统计与资料一次请求返回，页面首屏只发一个请求。

**Non-Goals:**

- 不改造认证体系（JWT 结构、Cookie 策略、密码哈希算法保持不变）。
- 不新增数据库表或字段，不做数据迁移。
- 不实现头像、邮箱验证、公开主页、账号注销、多设备会话下线。

## Decisions

### 1. 新增独立 `app/modules/profile/` 模块

**选择**：新建 `profile` 模块（`schemas.py`、`repository.py`、`router.py`），前缀 `/api/v1/profile`，复用 `auth.dependencies.get_current_user` 与 `auth.csrf.require_csrf`。

**理由**：`auth` 负责注册、登录、会话与凭据校验；个人资料读写和数据统计属于自助账号能力，独立模块便于后续扩展（如偏好设置）。两者通过既有依赖组合，而非复制认证逻辑。

**备选**：直接扩展 `auth/router.py`。文件更少，但会让 auth 同时承担统计查询与资料 CRUD，边界变模糊。

### 2. `GET /profile` 聚合资料、统计与最近会话

**选择**：单接口返回 profile、`stats`（`threadCount`、`planCount`）和 `recentThreads`（最多 5 条，按 `updated_at` 倒序）。

**理由**：用户中心首屏需要全部数据，单次往返减少加载态和错误分支。统计走两条 `COUNT(*)`，命中 `idx_chat_threads_user_updated` / `idx_ops_plans_user_updated`。

**备选**：拆分 `/profile` 与 `/profile/stats`。当前只有用户中心消费，拆分没有收益；若未来首页或管理端复用统计，再拆。

### 3. 增加 `initialThreadId` 支持从最近会话继续

**选择**：`AdvisorPage` 增加可选 `initialThreadId`；用户中心点击最近会话时导航到 `/advisor?thread=<id>`，`App` 解析查询参数传入。

**理由**：复用现有会话加载逻辑，不复制对话页逻辑。查询参数比路由状态更简单，刷新后仍能定位会话。

**备选**：只跳转 `/advisor` 不定位会话。体验差；备选是把最近会话做成纯展示，但用户预期是「继续」。

### 4. 保持手写路由，新增 `/me` 与 `/me/settings`

**选择**：`App.tsx` 继续用路径字符串分支；`/me` 与 `/me/settings` 渲染同一个 `UserCenterPage`，用 `section` prop 决定左侧菜单选中项。未登录访问时记录目标路径，登录成功后跳回。

**理由**：现有三个路由都用这套方式，新增两个不值得引入 react-router；单页双栏共享资料加载与保存逻辑。

**备选**：引入 react-router。会带来全量路由改造和依赖升级，超出本次范围。

### 5. 用户名只读，邮箱可直接修改但不做验证

**选择**：`PATCH /profile` 只接受 `displayName` 与 `email`；用户名由请求 schema 忽略。邮箱统一去空白、转小写并做唯一性校验（409）。不发送验证邮件。

**理由**：用户名是登录标识，修改会牵连登录语义；项目没有邮件基础设施，加入验证会显著扩大范围。前端在保存邮箱时提示「请确认邮箱可正常接收邮件」。

**备选**：允许改用户名。需要处理会话、历史记录中的展示与登录习惯，风险高于收益。

### 6. 修改密码校验当前密码，成功后就地续期当前会话

**选择**：`POST /profile/password` 校验 `currentPassword`，新密码 8–128 位；成功后重新 `set_session_cookie`，当前浏览器无需重新登录。

**理由**：满足「本人操作」的基本安全要求；续期避免当前用户在改密后被登出。JWT 不含 token 版本，其他设备会话不会失效，作为已知限制记录。

**备选**：引入 `token_version` 或 `password_changed_at` 声明并在 `get_current_user` 比对，可让所有旧会话失效。改动认证链路，留待有安全需求时单独提案。

### 7. 会话状态由 App 回写

**选择**：`UserCenterPage` 保存成功后通过 `onSessionUpdate(user)` 把更新后的用户摘要回写 App 的 `session`，头部立即显示新显示名。

**理由**：App 已是会话唯一来源，避免再引入上下文或状态库。

## Risks / Trade-offs

- **邮箱填错导致无法找回账号** → 前端二次确认文案；后续可加邮箱验证流程。
- **改密码后其他设备仍保持登录** → 文档明确限制；需要时通过 token 版本改造解决。
- **统计接口随数据增长变慢** → 两条计数已走用户维度索引；数据量显著增长后再考虑缓存或异步聚合。
- **`/me` 未登录跳转体验** → 登录成功后按记录的路径返回，避免用户重复点击。
- **最近会话指向已删除会话** → 打开失败时展示错误并停留在助手页，不阻塞其他操作。

## Migration Plan

- 无数据库变更，无需迁移。
- 部署：后端新增模块并注册路由，前端重新构建；接口为新增，旧客户端不受影响。
- 回滚：移除路由注册与前端入口即可，数据库无残留。

## Open Questions

- 无。剩余可延后项（头像、邮箱验证、多设备下线）已列入非目标，不影响本设计。
