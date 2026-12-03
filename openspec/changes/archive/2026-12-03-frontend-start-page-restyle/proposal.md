# Proposal

## Why

当前首页同时承担品牌介绍、文档库和原理说明，真正的第一动作「提一个问题」被压在大段 Hero 和卡片之后；页面上还密集使用等宽大写英文眉标、双语浮标、文档编号和版权小字，视觉噪音高于信息本身。把首页改成类似 Gemini 的开始页，可以让用户进入后立即开始提问，同时把文档库和说明收进清晰的二级入口。

## What Changes

- 将 `/` 首页改为极简开始页：品牌标识、主标题、一个居中的大输入框、三个推荐问题，以及登录后的最近会话。
- 文档库从首页主体移到独立页面 `/documents`，保留类型筛选和文档卡片；卡片去掉 `MANUAL`、`DOC-101`、`VER`、英文文件名等装饰性编号，仅保留类型、标题、描述、适用范围和版本。
- 原「原理」区块改为独立页面 `/guide`（使用说明），保留 01/02/03 结构，去掉英文副标和眉标。
- 全站移除装饰性微文案：等宽大写眉标、双语浮标、品牌英文副标、页脚版权小字；真实元数据（版本、时间、来源、引用编号）保留并改为正常字号的中文呈现。
- 开始页输入框支持「先输入、提交时再登录」：未登录时保留草稿并弹出登录框，登录后进入顾问页自动建会话并发送；已登录时直接进入顾问页发送。该流程只使用现有接口。
- **BREAKING**：首页不再直接展示文档库；依赖首页锚点 `#documents` 进入文档库的入口改为导航到 `/documents`。
- 不做：文件/图片上传、未登录匿名对话、模型或检索模式切换、任何接口或后端改动。

## Capabilities

### New Capabilities

- `frontend-experience`: 前端开始页、文档库页、使用说明页的信息架构与导航，装饰性文案的使用边界，以及开始页到登录/顾问页的交接行为。

### Modified Capabilities

<!-- 无：现有 spec 覆盖后端检索、对话与知识库数据语义，本次仅改变前端呈现和前端路由，不改变已有需求。 -->

## Impact

- 前端路由与页面：`frontend/src/App.tsx`（新增 `/documents`、`/guide` 分支，保留现有 `/advisor`、`/me`）、新增 StartPage / DocumentLibraryPage / GuidePage 组件，`HomePage.tsx` 缩减或替换。
- 前端组件：`DocumentCard.tsx`（卡片信息层级）、`AuthModal.tsx`、`RegisterPage.tsx`、`UserCenterPage.tsx`、`AdvisorPage.tsx`、`SourceDrawer.tsx`（仅去除装饰性小字，不改交互）。
- 样式：`frontend/src/styles.css`（开始页、文档库页、说明页、统一字号与留白；删除 eyebrow 等微文案样式）。
- 接口：无变更。继续使用 `GET /documents`、`GET/POST /chat-threads`、`POST /chat`、`GET /auth/me` 等现有端点，`frontend/src/api.ts` 不改。
- 依赖：不新增第三方依赖。
- 协作：与进行中的 `document-images`（文档卡片图片位、Markdown 图片）和 `chat-trace-and-citations`（思考过程、来源抽屉）并行时，保留其图片插槽与 trace/引用 DOM，只调整外层版式与文案。
- 预览：已产出的静态稿 `design/home-redesign-preview.html` 仅用于评审，不参与运行时。
