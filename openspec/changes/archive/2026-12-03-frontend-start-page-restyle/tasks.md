# Tasks

## 1. 路由与共享骨架

- [x] 1.1 在 `frontend/src/App.tsx` 增加 `/documents`、`/guide` 分支，根路径渲染新的 `StartPage`；保留 `/advisor`、`/me`、`/register` 现有逻辑；验证：`npm run dev` 后直接访问 `/`、`/documents`、`/guide` 均渲染对应页面，`/advisor` 行为不变
- [x] 1.2 处理旧锚点兼容：访问 `/` 且 hash 为 `#documents` 时重定向到 `/documents`；验证：打开 `/#documents` 后地址变为 `/documents` 且展示文档库
- [x] 1.3 新增共享 `SiteHeader` 组件（品牌、运维文档、使用说明、账号菜单），用 `navigate()` 切换页面并同步选中态；验证：在三个页面点击导航能正确跳转，品牌点击回到 `/`
- [x] 1.4 新增草稿存储工具（`sessionStorage` 键 `wattsentry.consultDraft` 的写入、一次性读取、清除）；验证：在浏览器控制台写入后刷新仍在，读取一次后键被删除

## 2. 开始页

- [x] 2.1 新增 `StartPage`，按 `design/home-redesign-preview.html` 实现品牌、标题、输入框、推荐问题和最近会话区域；验证：`npm run build` 通过，1440px 截图与静态稿结构一致
- [x] 2.2 接入最近会话：已登录时调用现有 `listChatThreads()` 取更新时间最新的三条，点击进入 `/advisor?thread=<id>`；请求失败时静默为空；验证：登录后开始页显示三条会话，点击后顾问页打开对应会话，断开网络时开始页仍可用
- [x] 2.3 实现开始页提交：空输入不提交；已登录直接进入顾问页；未登录先写入草稿并弹出登录框；取消登录后输入框保留原值且草稿被清除；验证：分别走通已登录、未登录登录成功、取消登录、空输入四条路径
- [x] 2.4 在 `AdvisorPage` 增加 `initialDraft` 与 `onDraftConsumed`：无活动会话时先创建会话再发送草稿，发送后清除草稿；用 ref 防止 StrictMode 重复发送；会话创建失败时展示错误并把草稿回填输入框；验证：登录后自动发送一次且只创建一条会话，断开后端时错误可见且草稿未丢

## 3. 文档库页面

- [x] 3.1 从 `HomePage` 抽出 `DocumentLibraryPage`，承接筛选、加载/错误/空态、文档详情弹窗与「咨询助手」入口；验证：`/documents` 能加载真实文档，切换四类筛选结果正确，详情弹窗可打开，咨询进入顾问页
- [x] 3.2 按 spec 精简 `DocumentCard`：保留类型、标题、描述、适用范围、版本与详情入口，移除 `MANUAL`、`DOC-###`、`VER`、英文文件名与要点胶囊；保留 `image_url` 图片插槽和加载失败兜底；验证：含图文档展示图片，无图文档展示类型渐变与中文单字，`npm run build` 通过
- [x] 3.3 将顾问页「返回文档库」从 `/` 改为 `/documents`；验证：从文档库进入顾问页后点击返回，落回 `/documents`

## 4. 使用说明页面

- [x] 4.1 新增 `GuidePage`，展示 01/02/03 三条中文说明与免责声明，复用现有配色与间距；验证：`/guide` 正常渲染，页面中不出现英文副标或眉标

## 5. 全站微文案清理

- [x] 5.1 清理 `AuthModal`、`RegisterPage`、`UserCenterPage`、`AdvisorPage`、`SourceDrawer` 中的装饰性小字（品牌英文副标、眉标、消息署名、`LIVE`、英文标签），保留版本、时间、来源和引用编号等功能元数据；验证：grep 不再命中原有英文眉标文案，`npm run build` 通过
- [x] 5.2 删除 `styles.css` 中因改版失效的 `.eyebrow*`、`.hero*`、`.radar*`、`.principles*`、`.page-shell` 等样式，并确认无其他组件引用；验证：grep 类名无残留引用，构建通过
- [x] 5.3 统一新页面的字号、行高、留白与焦点样式，`--mono` 仅用于代码块和引用编号；验证：1440px 下开始页/文档库/说明页层级清晰，键盘 Tab 焦点可见

## 6. 响应式与回归

- [x] 6.1 补齐 ≤900px 与 ≤640px 断点，确保输入框、发送按钮、导航、筛选在 390px 视口内完整可触达；验证：390px、768px、1440px 三档截图无横向滚动或裁切
- [x] 6.2 回归进行中能力：文档卡片图片（`document-images`）正常显示，顾问页思考过程可展开、引用可点击打开来源（`chat-trace-and-citations`）；验证：各抽查一次含图文档与含引用回答
- [x] 6.3 回归认证与个人中心：登录、注册、退出、我的主页与个人中心设置可用；验证：逐条走通并确认页面无装饰小字残留
- [x] 6.4 确认接口零改动并完成构建：`git diff -- frontend/src/api.ts` 为空，`npm run build` 通过；验证：diff 无输出且构建成功

## Workflow follow-up

- 实现前先确认 `document-images` 与 `chat-trace-and-citations` 的当前状态，必要时基于其最新改动实现，避免覆盖图片插槽与 trace/引用 DOM。
- 实现完成后运行 `openspec validate frontend-start-page-restyle --strict`。
- 评审通过后归档该 change。
