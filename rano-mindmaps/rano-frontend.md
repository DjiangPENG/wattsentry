# Rano 前端技术架构（frontend）

## 技术栈

- React 18.3
- TypeScript 5.6
- Vite 6
- Ant Design 5.22
- @ant-design/icons 6
- ESLint 9 + react-hooks / react-refresh
- 样式：单一 styles.css + ConfigProvider 主题令牌

## 应用骨架

- main.tsx
  - React.StrictMode
  - ConfigProvider 主题
    - 品牌绿 #0c6f61
    - 米白容器 #fffefa
    - 圆角 10 ~ 22
    - 中文优先字体栈
    - 按钮/输入框/弹窗组件级样式
  - 引入 antd reset.css 与 styles.css
- App.tsx
  - 自实现路由：History API + popstate
  - / → HomePage
  - /advisor → AdvisorPage（需登录）
  - navigate() pushState + 派发 popstate
  - 登录 / 退出 / 会话过期处理
  - 未使用 react-router
- auth.ts
  - localStorage key rano-assistant-auth-v1
  - readSession / saveSession / clearSession
  - DEFAULT_SESSION 演示用户 id=1

## 页面

- HomePage 首页 / 文档库
  - Header：品牌 / 导航 / 登录态
  - Hero：产品主张「有据可查」
  - 三条原则
    - 父子块检索
    - 引用可核验
    - 参数有边界
  - 文档库
    - Segmented 类型筛选：全部/手册/故障/规范/FAQ
    - DocumentCard 卡片网格
    - AbortController 取消过期请求
    - 加载 / 错误 / 空态 / 重试
  - 文档详情 Modal
  - AuthModal 登录弹窗
  - 咨询入口：未登录先登录，登录后跳转 /advisor
- AdvisorPage 网优对话
  - 会话侧栏
    - 会话列表按更新时间排序
    - 新建会话
    - 重命名会话
    - 删除确认 Modal.confirm
  - 消息区
    - 用户 / 助手消息气泡
    - MarkdownMessage 渲染
    - 新消息自动滚到底部
    - 历史消息加载
  - 流式输出
    - SSE 逐段追加
    - 发送中禁用输入
    - 空回复兜底提示
  - 引用展示
    - [ref-xxx] 渲染为数字角标
    - 点击查看来源章节
    - 组件已具备，事件尚未接线
  - 输入区
    - 建议问题
    - 发送按钮
  - 异常态
    - 网络错误提示
    - 会话过期回首页

## 组件

- MarkdownMessage 自制 Markdown 渲染器
  - 块级解析
    - 标题 h1~h6
    - 段落
    - 引用块
    - 有序 / 无序列表
    - 代码块
    - 表格
  - 行内解析
    - 链接
    - 粗体
    - 行内代码
    - 引用角标按钮
  - 下载地址占位符替换为 DOC_DOWNLOAD_URL
  - sourcePattern 动态正则匹配引用
- BrandMark SVG 品牌标识
- DocumentCard 文档卡片
- AuthModal 模拟登录
- docTypeLabels 类型中文映射

## 数据层 api.ts

- request() 封装
  - API_BASE = /api/v1
  - credentials: include
  - x-user-id 请求头
  - ApiError 统一错误类型
  - 204 No Content 处理
- documents：listDocuments(doc_type, signal)
- chat-threads
  - listChatThreads
  - createChatThread
  - getChatHistory
  - renameChatThread
  - deleteChatThread
- streamChat SSE 客户端
  - fetch POST /api/v1/chat
  - 空行分帧
  - TextDecoder 流式解码
  - event: message / error / done
  - 未收到事件时抛「未收到回复」
  - additional_info 事件未处理

## 类型定义 types.ts

- DocType
- KnowledgeDocument
- ChatThread
- ChatMessage / ChatHistory
- UserSummary / AuthSession

## 构建与部署

- 开发
  - vite dev :5173
  - /api 代理到 127.0.0.1:8200
  - VITE_BACKEND_HOST / VITE_BACKEND_PORT
- 构建 tsc -b && vite build
- Dockerfile 多阶段
  - node:20-alpine 构建
  - nginx:1.27-alpine 运行
  - 构建产物 dist → nginx html
- nginx.conf
  - /api/ 反代 BACKEND_HOST:BACKEND_PORT
  - proxy_buffering off 保证 SSE
  - SPA fallback → index.html

## 现状风险与待办

- additional_info 未消费，引用角标不生效
- documents/download 接口缺失
- 模拟登录，localStorage 可伪造身份
- 手写路由，无 404 / 深链校验
- 无测试
- ChatMessage 类型未覆盖引用来源


