# Design

## Context

参见 proposal.md 的 Why。当前实现（需要保留的约束）：

- 对话通过 `POST /api/v1/chat` 返回 SSE，事件类型为 `message`、`interrupt`、`additional_info`、`done`（`agent-service/app/modules/chat/service.py`）。
- 检索工具在 `agent-service/app/agents/tools.py` 中生成 `ref-001` 形式的来源，并通过 `get_stream_writer()` 发 `additional_info`；每次工具调用都从 001 重新编号。
- `ChatService` 当前用赋值保存 `additional_info`，多次检索会覆盖前一次。
- 历史消息接口按 AI 消息 id 返回 `additional_info`（`app/modules/chat_thread/service.py`）。
- 前端 `MarkdownMessage` 已支持 `sourceRefs` 和 `onSourceClick`，但 `AdvisorPage` 没传；`api.ts` 不识别 `additional_info`；`ChatMessage` 类型没有来源字段。
- LangGraph 版本内置 `tools` 流模式和 `ToolCallTransformer`（`langgraph.prebuilt.ToolCallTransformer`），事件包含 `tool-started` / `tool-finished` / `tool-error`。
- 文档元数据共享，`documents.doc_name` 对应 `agent-service/data/raw/kb/` 下的文件；目前没有原文下载接口。

## Goals / Non-Goals

**Goals:**

- 在不改动现有对话 SSE 主流程的前提下，增加思考过程与来源的流式事件。
- 让一条回答内多次检索的来源正确合并、编号，并能从引用定位到原文。
- 思考过程与来源随消息持久化，刷新后不丢失。
- 保持现有 Markdown 渲染器与来源点击入口可复用。

**Non-Goals:**

- 不展示模型内部思维链（DeepSeek thinking 仍关闭）。
- 不做文档图片抽取与展示（由 `document-images` 负责）。
- 不改变方案确认（interrupt）的交互逻辑。
- 不做来源全文搜索、收藏或导出。

## Decisions

### 1. 用 LangGraph 的 `tools` 流模式获取工具轨迹

**选择**：注册 `ToolCallTransformer`，让 `astream_events(version="v3")` 额外要求 `tools` 流模式；`ChatService` 处理 `method == "tools"` 的事件。

**理由**：事件原生带 `tool_call_id`、`tool_name`、`input`、`output`，与工具执行生命周期严格对应；不需要从流式消息增量里猜工具参数。

**备选**：从 `AIMessage.tool_calls` 和 `ToolMessage` 反推。工具参数在流式增量中可能分片到达，容易漏掉或重复，不采用。

### 2. 意图路由通过 custom 事件发送，并转换为用户可读文案

**选择**：`route_node` 在拿到 `RouteResult` 后用 `get_stream_writer()` 发 `{"type": "trace", "data": {...}}`；闲聊分支同样发一条。发送前把理由里的内部工作流标识替换为「推荐方案」「转人工」等用户可读名称，并记录路由耗时。

**理由**：意图只在路由节点产生，messages 流里没有结构化理由；但原始 `RouteResult.reason` 可能包含 `recommendation_plan` 这类内部名称，不应直接展示给用户。

**备选**：把意图写进 `active_workflow` 让前端猜。缺少理由且时序不明确，不采用。

**现状说明**：`app/main.py` 当前直接初始化助手子 Agent，不经过 orchestrator，因此线上默认只产生工具步骤；如果后续把 `app.state.agent` 切换为 `init_orchestrator`，意图步骤会自动出现，前端无需改动。

### 3. 默认展示用户可读信息，按需展开执行细节

**选择**：后端把工具函数名映射为「检索知识库」「查询候选文档」「保存处置方案」等展示名称；trace 步骤同时携带原始工具标识、调用参数、返回内容（上限 12000 字符，超出标记截断）。前端默认只渲染用户可读名称、状态、耗时和摘要，用户点击某一步后才展开参数与返回内容，返回内容先显示预览、再按需「展开全部」。

**理由**：默认平铺工具名和 JSON 会显得像后端日志；但完全隐藏又无法核对助手到底检索了什么。图 1 的做法是分组 + 默认收起 + 展开查看细节，兼顾简洁和可验证性。

**备选**：只在后端日志保留细节，前端永远不展示。用户无法核对检索输入和返回，不采用。

### 4. 引用标识在工具阶段生成，展示编号在服务端分配

**选择**：

- `retrieve_document_chunks` 每次调用生成一个短 token，来源 key 形如 `ref-<token>-001`；
- 系统提示词要求模型逐字使用检索结果 JSON 中的 key；
- `ChatService` 按事件到达顺序合并来源并写入 `number`（1、2、3…）。

**理由**：唯一标识必须在模型生成答案前确定，否则多次检索的 `ref-001` 会冲突；展示编号集中分配，前端只负责渲染。

**备选**：服务端在回答生成后重写引用标记。无法区分不同检索的相同局部编号，且改写正文风险高，不采用。

### 5. Trace 与来源按 AI 消息持久化

**选择**：`AgentState` 增加 `trace_info: dict[message_id, list[TraceStep]]`（merge reducer）；流结束后与 `additional_info` 一起写入最终 AI 消息 id。历史接口同时返回 `trace` 和 `additional_info`。

**理由**：与现有 `additional_info` 的持久化方式一致，刷新页面即可恢复；旧消息缺少字段时前端按空处理。

**备选**：只在前端内存中保留。刷新即丢失，不满足用户确认的持久化要求。

### 6. 来源面板使用固定右侧栏

**选择**：`AdvisorPage` 增加 `.advisor-page--with-source` 状态，右侧渲染 `.source-drawer`；窄屏（<= 1120px）改为覆盖式面板。

**理由**：图 2 的效果是并排阅读，固定栏不会遮住正在核对的答案；复用现有 CSS 栅格即可。

**备选**：`antd Drawer` 遮罩层。会盖住聊天内容，不适合逐句核对，不采用。

### 7. 原文下载放在文档模块

**选择**：新增 `GET /api/v1/documents/{doc_id}/file`，按 `doc_id` 查 `doc_name`，校验解析后的路径位于 `data/raw/kb/` 内，再用 `FileResponse` 内联返回。

**理由**：知识库文档对所有访问者共享（与现有列表接口一致），不需要额外权限模型；路径校验集中在一个端点。

**备选**：nginx 直接挂载 `data/raw/kb`。需要在部署层增加挂载和路径规则，且开发态绕过 FastAPI，不采用。

### 8. SSE 事件解析保持向后兼容

**选择**：新增 `trace` 事件；`additional_info` 事件继续使用，但前端改为解析为对象并累加。未知事件仍然忽略。

**理由**：老版本前端继续可用；新前端同时处理两种来源字段。

## Risks / Trade-offs

- **嵌套子图中的 `tools` 事件是否透传** → v3 强制 `subgraphs=True`，但仍需先用一次真实对话验证 `method == "tools"` 在子 Agent 中可见；若不可见，退化为从消息派生工具步骤。
- **中断与续跑的 trace 拼接** → 保存方案会触发 interrupt，中断前后的步骤可能属于不同执行段；首版按最终 AI 消息聚合，允许续跑段单独展示，不阻塞上线。
- **模型不严格引用唯一标识** → 前端对无法映射的标记按普通文本展示；提示词中加入逐字引用要求，并在验收用例中覆盖。
- **来源内容体积** → 来源原文需要进状态和接口，长文档会让状态变大；沿用现有父块内容，不额外截断，后续如超限再限制单条长度。
- **原文下载的路径安全** → 解析 `Path.resolve()` 后必须位于 KB 根目录内，否则返回 404；对文件类型只做白名单映射。
- **历史消息兼容** → 旧消息没有 `trace`/来源字段时前端按空数组处理，不显示空区块。

## Migration Plan

- 无数据库迁移；checkpointer 状态新增字段是追加式的。
- 部署顺序：后端先上线（新增事件与接口），前端随后构建；旧前端会忽略新事件。
- 回滚：前端移除来源面板和 trace 渲染即可；后端新增事件与下载接口可保留，不影响旧行为。

## Open Questions

- 无。工具事件透传和中断拼接均已列为验收/降级项，不改变规格与任务拆分。
