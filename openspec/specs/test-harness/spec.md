# test-harness Specification

## Purpose

让应用模块在导入时不触发外部依赖初始化，并提供不依赖真实 Milvus、Postgres 或 LLM 的 Fake-first 测试基线。

## Requirements

### Requirement: 外部依赖延迟初始化

导入应用模块 SHALL NOT 加载向量模型、创建 Milvus 客户端或构造意图路由模型；这些依赖 MUST 在首次通过 getter 使用时才初始化。

#### Scenario: 未启动 Milvus 时导入应用

- **WHEN** Milvus 地址不可达且未启动向量服务，执行 `import app.main`
- **THEN** 导入成功完成，不尝试连接 Milvus，也不加载向量模型

#### Scenario: 首次使用才初始化

- **WHEN** 首次调用 `get_rag()` 或 `get_router()`
- **THEN** 才创建对应的向量模型、Milvus 客户端或意图路由模型

### Requirement: 懒加载资源单例

`get_rag()` 与 `get_router()` SHALL 在同一进程内返回同一个实例；重复调用 MUST NOT 重复初始化依赖。

#### Scenario: 重复获取

- **WHEN** 连续多次调用 `get_rag()` 或 `get_router()`
- **THEN** 每次返回同一个对象，底层依赖只构造一次

### Requirement: 未初始化关闭安全

`close_rag()` SHALL 在资源从未初始化时安全返回；资源已初始化时 MUST 释放并允许后续 `get_rag()` 重新创建。

#### Scenario: 未使用就关闭

- **WHEN** 应用启动后没有发生任何检索，关闭阶段调用 `close_rag()`
- **THEN** 不抛出异常，也不初始化向量模型或 Milvus

#### Scenario: 使用后关闭并重建

- **WHEN** `get_rag()` 已创建资源后调用 `close_rag()`，随后再次调用 `get_rag()`
- **THEN** 旧资源被关闭，新调用创建并返回新的实例

### Requirement: 应用启停不触发检索初始化

应用启动与关闭流程 SHALL NOT 因导入关闭函数或执行生命周期而初始化 RAG 资源；只有实际检索才触发初始化。

#### Scenario: 无检索的启动与关闭

- **WHEN** 应用在无 Milvus 的环境中启动、调用 `/health` 后关闭
- **THEN** 启动和关闭都成功，过程中不创建向量模型或连接 Milvus

### Requirement: Fake-first 测试隔离

测试 SHALL 使用 Fake 仓库、会话、模型或向量存储替身，MUST NOT 打开真实数据库、Milvus 或模型网络连接；覆盖错误信封、鉴权以及懒加载 getter 的使用与就绪。

#### Scenario: 鉴权用例使用替身

- **WHEN** 运行注册、登录、`/me` 与 CSRF 拒绝用例
- **THEN** 数据库仓库与会话由 Fake 提供，不连接 Postgres，失败响应仍为统一错误信封

#### Scenario: getter 用例使用替身

- **WHEN** 运行 getter 的按需初始化、单例与关闭用例
- **THEN** 向量模型与 Milvus 构造由 Fake 替代，不加载真实模型或访问网络

#### Scenario: 全量测试无外部服务

- **WHEN** 在没有 Milvus 与 Postgres 的环境运行测试套件
- **THEN** 全部用例通过，且没有用例尝试建立真实连接
