# Proposal

## Why

`agent-service` 目前没有任何自动化测试，父子块切分与章节路径拼接、orchestrator 路由与节点、引用来源合并编号这些纯逻辑只能靠人工回归。近期引用、思考过程、文档图片等改动都会持续触碰这些逻辑，缺少测试基线意味着回归成本高、发现晚。现在补一条不依赖数据库、模型和 `.env` 的纯逻辑测试基线，后续每次改动都能被快速验证。

## What Changes

- 在 `agent-service/tests/` 新增 pytest 测试，覆盖：
  - Markdown 父子块切分（按标题分层、子块切分、父块字段）；
  - 章节路径拼接（`section_path` 提取、子块正文前缀）；
  - orchestrator 节点（意图理由脱敏、上轮 AI 消息查找、各工作流节点、`route_node` 分支）；
  - 引用编号（来源合并去重与展示编号、引用标识渲染、文档 id 排序与摘要）及意图规则匹配、状态合并 reducer。
- 新增 `agent-service/tests/conftest.py`：在导入 `app` 前注入假环境变量并隔离 `.env`，保证测试不连数据库、不调用模型、不读取真实 `.env`。
- 新增 `agent-service/baseline/test-baseline.md`：记录 pytest 全绿时的通过用例数 N、覆盖清单，以及 3 处随机改坏实验（改坏后必须变红、恢复后必须变绿）。
- 不修改 `app/` 下的业务代码，不改变任何接口或运行行为；不新增运行时依赖，pytest 仅在执行测试时装入现有虚拟环境。

## Capabilities

### New Capabilities

无。本变更只补充测试基线，不改变系统可观测行为，因此不新增 spec 能力。

### Modified Capabilities

无。现有能力的 requirement 不变；测试只是对已有行为的验证。

## Impact

- 新增文件：`agent-service/tests/**`、`agent-service/baseline/test-baseline.md`。
- 不改动：`agent-service/app/**`、`pyproject.toml`、数据库、Milvus、模型服务。
- 被测模块：`app/rag/pipeline.py`、`app/agents/orchestrator.py`、`app/agents/schemas.py`、`app/agents/intent_router.py`、`app/modules/chat/service.py`。
- 验证方式：`pytest` 全绿记录 N；对 3 处逻辑随机改坏后测试必须失败，恢复后重新全绿。
