# rag-query-capacity Specification

## Purpose

约束 RAG 运行时的启动方式与查询并发，确保模型加载不阻塞事件循环，并发检索不会让 CPU 推理失控，意图识别也不会挤占检索所需的执行资源。

## Requirements

### Requirement: 可选的启动后台预热 RAG

默认配置下，启动阶段 SHALL NOT 主动初始化 RAG runtime，首次检索时才加载。显式开启 `RAG_WARMUP_ON_STARTUP` 后，服务 SHALL 在后台开始初始化；预热 MUST NOT 阻塞生命周期、健康检查或登录等无关接口。预热失败 MUST 记录错误并保持服务可用，后续首次检索 MUST 重新尝试初始化。

#### Scenario: 默认不预热

- **GIVEN** 未开启 `RAG_WARMUP_ON_STARTUP`
- **WHEN** 应用启动
- **THEN** 不在启动阶段初始化 RAG，首次检索时才加载

#### Scenario: 开启预热不阻塞健康检查

- **GIVEN** 显式开启 `RAG_WARMUP_ON_STARTUP`
- **WHEN** 应用启动并开始在后台加载 embedding 模型
- **THEN** `GET /health` 在正常时限内返回 `200`，不等待模型加载完成

#### Scenario: 预热失败不阻止启动

- **GIVEN** 显式开启预热且启动时 Milvus 或模型缓存不可用
- **WHEN** 后台预热失败
- **THEN** 服务保持可用并记录错误，恢复后首次检索可以成功初始化

### Requirement: 检索初始化不阻塞事件循环

首次检索触发 RAG runtime 初始化时，初始化工作 MUST 在事件循环之外执行；其他 HTTP 请求 MUST 在初始化期间继续得到处理。

#### Scenario: 模型加载期间其他请求仍可响应

- **GIVEN** 首次检索正在加载耗时较长的 embedding 模型
- **WHEN** 另一个客户端请求健康检查或会话列表
- **THEN** 该请求在正常时限内返回，不等待模型加载

### Requirement: 查询 embedding 并发上限

同时执行的 query embedding MUST NOT 超过 `RAG_QUERY_CONCURRENCY` 配置的并发数，默认值为 2。多概念检索拆出的并发子查询 MUST 共享同一上限。配置值小于 1 时 MUST 按 1 处理。

#### Scenario: 并发检索受上限约束

- **GIVEN** `RAG_QUERY_CONCURRENCY=2`
- **WHEN** 四个用户同时触发文档检索
- **THEN** 任意时刻最多两个 query 在编码，其余等待前序编码完成

#### Scenario: 多概念检索共享上限

- **GIVEN** 单个问题被拆成三个概念子查询
- **WHEN** 三个子查询并发执行
- **THEN** 它们的 embedding 仍受同一个并发上限约束，不会绕过限制

#### Scenario: 非法配置回退

- **WHEN** `RAG_QUERY_CONCURRENCY` 被配置为 0 或负数
- **THEN** 系统按并发数 1 执行，不报配置错误

### Requirement: 意图识别异步执行

意图识别 SHALL 通过异步模型调用完成，MUST NOT 占用检索和文件操作共用的默认同步执行器。寒暄等规则匹配 MUST 继续在无模型调用的情况下直接返回。

#### Scenario: 并发对话不挤占检索线程

- **GIVEN** 多个对话同时进行意图识别
- **WHEN** 其中一个对话进入文档检索
- **THEN** 检索的模型加载与 embedding 不因意图识别占用线程而排队

#### Scenario: 寒暄仍然不调用模型

- **WHEN** 用户发送“你好”或“谢谢”
- **THEN** 意图识别直接返回固定回复，不发起模型调用

### Requirement: 关闭时清理预热任务

应用关闭时 SHALL 取消尚未完成的预热任务，然后释放 RAG 资源。关闭流程 MUST NOT 因为预热仍在进行而无限等待，也 MUST NOT 产生未处理的异步异常。

#### Scenario: 预热中关闭应用

- **GIVEN** 显式开启预热且后台任务仍在加载模型
- **WHEN** 应用收到关闭信号
- **THEN** 关闭流程正常结束，日志中没有未处理的任务异常
