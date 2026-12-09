# secret-hygiene Specification

## Purpose

规定仓库内凭据的存放与生成方式，并通过提交门禁阻止默认口令、真实密钥和凭据形状的测试字面量进入版本控制。

## Requirements

### Requirement: 受版本控制的文件不得包含默认或真实凭据

受版本控制的文件 MUST NOT 包含可直接使用的默认凭据或真实凭据，包括数据库口令、对象存储口令、JWT 签名密钥和第三方 API key；运行时配置 MUST 来自环境变量或未入库的环境文件。测试与本地脚本中的临时凭据不受此限，但 MUST 按「测试与本地脚本使用临时凭据」生成。

#### Scenario: 扫描受版本控制的文件

- **WHEN** 对受版本控制的文件执行凭据扫描
- **THEN** 不存在默认凭据或真实凭据字面量，命中项仅为已复核的测试假值

#### Scenario: 配置缺失时应用启动

- **WHEN** 启动应用但未提供 `DB_PASSWORD`
- **THEN** 应用以配置错误终止启动，不得回退到内置口令

### Requirement: 部署口令必须显式配置

部署 compose MUST 从环境读取 Postgres 与 MinIO 口令，MUST NOT 提供可用的默认值；缺少所需变量时 compose MUST 报配置错误并拒绝启动。部署使用的数据库口令 MUST 与应用配置中的 `DB_PASSWORD` 一致。

#### Scenario: 缺少部署环境变量

- **WHEN** 未创建 `deploy/.env` 或其中缺少数据库/对象存储口令
- **THEN** compose 拒绝启动并指出缺失的变量

#### Scenario: 部署口令与应用一致

- **WHEN** 使用 `deploy/.env` 启动数据库并启动应用
- **THEN** 应用使用同一口令成功连接，且该口令不出现在受版本控制的文件中

### Requirement: 测试与本地脚本使用临时凭据

测试与本地脚本 MUST 在运行时生成临时凭据，MUST NOT 在源码中写死凭据形状的字面量；测试断言 MUST 引用生成后的值。演练与冒烟脚本创建的账号口令 MUST 每次运行随机生成，错误口令 MUST 由同一随机值派生。

#### Scenario: 测试运行

- **WHEN** 执行测试套件
- **THEN** 假 JWT、API key、token、密码与 CSRF 值均为运行时生成，源码中无对应固定字面量

#### Scenario: 本地脚本运行两次

- **WHEN** 连续两次运行演练或冒烟脚本
- **THEN** 两次创建的临时账号使用不同口令，且源码中不存在固定口令

### Requirement: 提交门禁扫描暂存内容

提交钩子 MUST 使用 `detect-secrets` 扫描暂存文件；命中基线外的凭据形态内容时 MUST 拒绝提交并报告位置；扫描器不可用时 MUST 失败关闭并给出安装提示，MUST NOT 静默跳过。

#### Scenario: 暂存内容引入凭据

- **WHEN** 暂存内容包含未获白名单的凭据形态字面量
- **THEN** 提交被拒绝，并输出文件名、行号与检测类型

#### Scenario: 扫描器不可用

- **WHEN** 提交时环境中缺少 `detect-secrets`
- **THEN** 提交被拒绝，并提示执行依赖安装命令

### Requirement: 基线只保留可追溯的假值

`.secrets.baseline` MUST 随仓库提交，且每一条允许项 MUST 对应已复核的非真实凭据；应用源码与部署配置 MUST NOT 被整体加入白名单。清理掉字面量后，基线 MUST 同步移除对应条目。

#### Scenario: 复核基线

- **WHEN** 检查 `.secrets.baseline`
- **THEN** 每条允许项都能对应到测试假值或明确的外部约束，且不存在覆盖应用源码的整目录排除

#### Scenario: 清理后收缩基线

- **WHEN** 原先命中基线的字面量已被运行时生成值替换
- **THEN** 重新生成基线后不再包含该条目
