# Spec Delta

## MODIFIED Requirements

### Requirement: 审批恢复

方案保存 SHALL 继续使用 `save_ops_plan` 内部的 `interrupt()`，MUST NOT 启用 `create_deep_agent` 的 `interrupt_on`。`/chat` 的 `decision` SHALL 为 `{interrupt_id: value}` 映射，方案中断支持 approve、edit、reject；未包含在映射中的其他中断 MUST 保持暂停。

#### Scenario: 用户批准

- **WHEN** `/chat` 以方案中断 id 映射提交 `action=approve`
- **THEN** 方案写入成功并返回方案 ID

#### Scenario: 用户编辑后批准

- **WHEN** `/chat` 以方案中断 id 映射提交 `action=edit` 与修改后的方案，且形状与 `doc_id` 校验通过
- **THEN** 系统保存修改后的方案并返回方案 ID

#### Scenario: 用户拒绝

- **WHEN** `/chat` 以方案中断 id 映射提交 `action=reject`
- **THEN** 不写入方案，返回取消提示

#### Scenario: 并行中断只恢复一个

- **WHEN** 同一轮存在多个待处理中断，`/chat` 只提交其中一个 id 的映射
- **THEN** 该中断对应分支继续执行，其余中断保持暂停

#### Scenario: 不启用 interrupt_on

- **WHEN** 初始化 DeepAgents 方案子代理
- **THEN** 创建参数中不包含 `interrupt_on`，审批仍由工具内部 `interrupt()` 完成
