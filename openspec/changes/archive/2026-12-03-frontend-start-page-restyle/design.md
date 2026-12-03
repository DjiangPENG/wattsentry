# Design

## Context

- 前端是 React 18 + Vite 6，没有路由库。`App.tsx` 用 `window.location.pathname` + `pushState` + `popstate` 做页面切换，已有 `/advisor`、`/me`、`/me/settings`、`/register` 分支。
- 当前 `HomePage.tsx`（约 420 行）同时包含顶栏、Hero、文档库、原理区、页脚、登录弹窗和文档详情弹窗；文档库与首页强耦合，锚点 `#documents` / `#service` 只在这个组件里有意义。
- 接口集中在 `api.ts`：文档列表、会话列表/创建/历史、流式聊天、认证与个人资料都已具备；`GET /chat-threads?thread=<id>` 的会话定位已由 `App.tsx` 的 `initialThreadId` 支持。
- 进行中的 `document-images` 依赖文档卡片的图片位与 Markdown 图片渲染；`chat-trace-and-citations` 依赖顾问页的 trace 与来源抽屉 DOM。本次改版必须保留这两块结构。
- 已评审的静态稿：`design/home-redesign-preview.html`（开始页 / 文档库 / 使用说明）。

## Goals / Non-Goals

**Goals:**

- 把首页拆成开始页、文档库页、使用说明页三个独立视图，导航清晰。
- 让“提一个问题”成为进入后的第一动作，并完成未登录 → 登录 → 自动发送的闭环。
- 建立统一的文案边界：装饰性英文/等宽小字移除，功能元数据保留。
- 保持现有接口、认证、会话和引用能力不变，且与两个进行中的 change 兼容。

**Non-Goals:**

- 不引入路由库或状态管理库。
- 不新增文件上传、匿名对话、模型切换等能力。
- 不重做登录、注册、个人中心和顾问页的信息结构，只做微文案与样式对齐。
- 不改后端、数据库、Milvus 或 `api.ts` 的契约。

## Decisions

### 1. 继续使用现有手写路由

在 `App.tsx` 增加 `path === '/documents'` 和 `path === '/guide'` 分支；`/` 渲染新的 `StartPage`。导航统一走 `navigate()`，保持 `pushState` + `popstate`。

- 备选：引入 react-router。否决，新增依赖且现有分支已足够，收益不足。
- 兼容：若访问 `/` 时带 `#documents`，在 `App` 初始 effect 中重定向到 `/documents`，避免旧链接失效。

### 2. 拆分组件，而不是继续堆在 HomePage

- 新增 `SiteHeader`：品牌、导航（运维文档 / 使用说明）、账号菜单；由开始页、文档库、说明页共用。
- 新增 `StartPage`：品牌、标题、输入框、推荐问题、最近会话；自带 `AuthModal`。
- 新增 `DocumentLibraryPage`：承接原文档库的筛选、卡片、加载/错误/空态与文档详情弹窗。
- 新增 `GuidePage`：静态三条说明 + 免责声明。
- `HomePage.tsx` 删除，避免两套首页并存；`BrandMark`、`DocumentCard`、`AuthModal`、`DocType` 等继续复用。
- 备选：保留 `HomePage` 作为开始页改名。否决，名称会与实际职责不符，且文档库逻辑仍需外移。

### 3. 开始页提问的草稿交接

开始页输入框用 `<form>` 提交：

1. 去空白后为空则不提交。
2. 已登录：`onConsult(text)` → `App` 保存草稿并 `navigate('/advisor')`。
3. 未登录：`App`/`StartPage` 先把草稿写入 `sessionStorage`（键 `wattsentry.consultDraft`），再打开登录框；登录或注册成功后进入 `/advisor`。
4. `AdvisorPage` 收到 `initialDraft` 后，若无活动会话则先 `createChatThread('储能运维咨询')`，再复用发送逻辑 `streamChat`；发送后回调 `onDraftConsumed` 清除草稿。
5. 用户取消登录：清空 `sessionStorage` 草稿，开始页输入框保留本地值。

选择 `sessionStorage` 而不是 URL query：问题文本可能较长且含现场信息，放在 URL 会进入浏览器历史；`sessionStorage` 只在当前标签页存活，消费后立即清除。

- 备选：进入顾问页只预填输入框，用户再点发送。否决，多一步操作，也不符合已确认的 Gemini 式体验。
- 严格模式防重：自动发送用 `useRef` 标记已消费的草稿；`takeDraft()` 读取后即删除，避免 React StrictMode 下重复创建会话。

### 4. 视觉与文案系统

- 复用现有蓝黑配色 token（`#1d7fb8` / `#38bdf8` / `#0c151b` / `#f5f7f8`）和字体变量，不新增色板。
- 新页面标题使用无衬线字体与更紧凑的字号层级；`--mono` 只保留给 Markdown 代码块与引用编号，不再用于装饰眉标。
- 背景使用单层柔和径向光晕，移除首页的网格、雷达、浮标和指标条。
- 删除 `.eyebrow*`、`.hero*`、`.radar*`、`.principles*`、`.page-shell` 等只在旧首页使用的样式；删除前用 grep 确认无其他引用。
- 卡片去掉 `MANUAL`、`DOC-###`、`VER`、英文文件名和高亮胶囊，保留类型、标题、描述、适用范围、版本与详情入口。
- 登录/注册/个人中心/顾问页只移除装饰性小字（品牌英文副标、眉标、消息署名、`LIVE`、章节英文标签等），不改交互与 DOM 结构；trace 与来源抽屉保持原样。

### 5. 文档卡片与进行中 change 的兼容

- 保留 `document-card__media` 图片插槽：有 `image_url` 时继续渲染图片，无图时用类型渐变 + 中文单字（手册/故障/规范/问答）兜底。
- 不删除 `DocumentCard` 的 `image_url`、`onError` 逻辑；`document-images` 的图片能力不受影响。
- 顾问页只改文案与间距，不触碰 `TraceBlock`、`SourceDrawer`、引用按钮的结构和回调。

### 6. 最近会话与导航

- 开始页在已登录时调用现有 `listChatThreads()`，按更新时间取前三条；失败时静默显示为空，不阻塞开始页。
- 点击最近会话进入 `/advisor?thread=<id>`，复用现有 `initialThreadId`。
- 顾问页「返回文档库」从 `/` 改为 `/documents`；文档详情里的「咨询助手」继续进入 `/advisor`。

### 7. 响应式与可访问性

- 断点：≤900px 文档卡片两列；≤640px 单列、导航压缩、账号只留头像。
- 所有 flex 文本容器补 `min-width: 0`，推荐问题允许截断，保证 390px 视口无横向滚动。
- 输入框使用表单语义，`Enter` 发送、`Shift+Enter` 换行；按钮与导航有可读的 `aria-label`；保留现有 `:focus-visible` 与减少动效规则。

## Risks / Trade-offs

- **StrictMode 重复发送** → 草稿一次性读取 + `useRef` 消费标记；发送前校验会话 ID。
- **注册路径丢失草稿** → 草稿先写入 `sessionStorage` 再进入注册页，登录和注册两条路径都从同一存储消费。
- **与进行中的 change 冲突** → 实现排在 `document-images`、`chat-trace-and-citations` 之后或基于其最新状态；只改外层版式与文案，保留图片插槽、trace 和来源 DOM；完成后重跑 `npm run build` 并回归引用点击。
- **删除旧样式误伤其他页面** → 删除前 grep 类名；`npm run build` + 三个页面截图检查。
- **旧锚点链接失效** → 在 `/` 检测 `#documents` 并重定向到 `/documents`。
- **会话创建失败** → 顾问页展示错误，并把草稿回填到输入框，允许用户重试。
- **开始页每次加载多一次会话列表请求** → 仅在已登录时请求，失败不提示，避免影响首屏。

## Migration Plan

纯前端改动，无数据或接口迁移。合并后随前端构建发布；回滚直接还原提交即可，无持久化状态需要清理。上线后旧首页的 `#documents` 链接通过重定向继续可用。
