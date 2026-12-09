# Proposal

## Why

引用抽屉的「打开文档」目前在新标签页直接打开 `/api/v1/documents/{id}/file`。后端以 inline 方式返回 Markdown 原始文件，浏览器只做纯文本展示：Markdown 标记裸露、没有站点导航与阅读排版、文档元信息缺失，用户也无法从文档回到发起引用的对话。运维人员核对规程时需要按章节定位、确认版本与适用边界，这个入口无法支撑。

## What Changes

- 新增站内路由 `/documents/:id`，以文档阅读页替代裸文件展示。
- 正文按文章语义渲染 Markdown 的标题、段落、列表、引用、表格、图片与代码块；图片继续使用现有的 `/api/v1/documents/{doc_id}/assets/{asset_name}` 地址。
- 阅读页展示文档类型、版本、适用范围、来源、文档编号与要点速览，并提供同类文档入口。
- 桌面采用三栏布局（本页目录 / 正文 / 文档信息），视口收窄时逐级收起：先隐藏信息卡，再隐藏目录并改为浮动目录按钮，最终为单栏阅读。
- 来源抽屉的「打开文档」改为打开站内阅读页，仍在新标签页打开；链接携带来源会话与引用标识，阅读页据此显示「返回对话」，并支持通过 `?section=` 定位到对应章节、在正文中高亮引用段落。
- 阅读页公开可访问，与文档库权限一致；元信息与正文复用现有 `GET /api/v1/documents` 与 `GET /api/v1/documents/{id}/file`，本次不新增后端端点。
- 文档库卡片现有的「查看详情」弹窗保持不变，本次只新增阅读页与引用入口，不改造文档库列表交互。
- 不包含全文搜索、打印样式、文档编辑与同类文档推荐接口；同类文档由前端按类型从现有列表结果中选取。

## Capabilities

### New Capabilities

- `document-reader`: 站内文档阅读页的路由、正文渲染、目录导航、元信息展示、来源上下文返回与响应式行为。

### Modified Capabilities

无。现有 `frontend-experience` 中关于文档库卡片、引用交互的要求保持不变，本次新增页面不改变这些既有契约。

## Impact

- 前端：`App.tsx` 增加 `/documents/:id` 路由分支；新增 `DocumentReaderPage.tsx`；`MarkdownMessage` 增加文章模式（标题原级映射、章节锚点 id）；`SourceDrawer` 的打开链接改为站内路由并携带会话与引用参数；`styles.css` 增加阅读页样式；`api.ts` 复用文档列表与正文获取。
- 后端：无新增端点，复用文档列表与文件接口；`/file` 已支持 inline 返回，前端以 `fetch` 读取文本。
- 部署：`frontend/nginx.conf` 已配置 `try_files ... /index.html`，`/documents/:id` 直接刷新可用；Vite 开发服务器默认支持 history fallback。
- 测试：新增 Playwright 用例覆盖从引用进入阅读页、目录跳转与窄屏目录；后端 pytest 不受影响。
- 视觉基准：`design/document-reader-preview.html`。
