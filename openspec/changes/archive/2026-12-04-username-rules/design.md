# Design

## Context

现状见 proposal.md。关键约束：

- 用户名同时是登录标识和展示内容（用户中心显示 `@username`），已有独立 `display_name` 字段承载自由文本。
- 存量账号 8 个（`demo`、`watt-djp`、5 个 `fault_drill_*`、`test01`、`123`），全部为 3–28 位 ASCII，且无大小写冲突。
- 数据库为 PostgreSQL 16，`users.username VARCHAR(80) UNIQUE`，迁移以 `deploy/wattsentry/postgres/migrations/` 下的幂等 SQL 手工执行。
- 用户名只允许 BMP 范围内的字符，这一约束同时简化了前后端长度计数的一致性。

## Goals / Non-Goals

**Goals:**

- 注册与登录对用户名的理解完全一致：长度口径、规范化、大小写处理相同。
- 中文双字名可注册，同时挡住空白、emoji、符号等难以支撑的输入。
- 存量账号零影响，迁移可安全重复执行、可回滚。

**Non-Goals:**

- 不做 UTS #39 同形字（confusables）检测；相似汉字（己/已/巳）仍可能共存。
- 不允许日文假名、韩文、带音标拉丁字母等其他 Unicode 字母。
- 不引入大小写不敏感的数据库扩展（`citext`）或 ORM 迁移框架。
- 不修改显示名、邮箱规则与 CSRF/会话机制。

## Decisions

### 1. 校验管线：trim → NFKC → 长度 → 字符集

统一在 `RegisterRequest` 的字段校验中完成，且顺序固定：

```
raw
 → strip()                 去掉首尾空白（含全角空格）
 → unicodedata.normalize("NFKC", ...)   全角/兼容字符折叠
 → 2 <= len(value) <= 32   按 Python 码点计数
 → re.fullmatch(r"[A-Za-z0-9_\-一-鿿]+")   # 字母/数字/_/- + 汉字基本区
 → 存储规范化后的值
```

理由：pydantic 的 `min_length`/`max_length` 默认作用于原始值，先 trim 后计数可修复「空白凑长度」；NFKC 让全角输入与 ASCII 输入落到同一唯一性空间。替代方案是把 trim 放在路由层，但那会让登录与注册的规范化逻辑分叉。

### 2. 字符集用显式白名单正则

允许集为 `[A-Za-z0-9_-]` 加汉字基本区 `U+4E00–U+9FFF`。不用 Python 的 `\w`，因为它会放进其他文字系统且依赖 Unicode 版本；也不用完整的 UAX #31 identifier 语法，因为对登录名而言收益小、解释成本高。首字符不额外限制，允许纯数字（与 Unix 惯例一致，也兼容存量 `123`）。

### 3. 大小写不敏感的唯一性：函数唯一索引 + 小写查询

- 迁移新增 `CREATE UNIQUE INDEX IF NOT EXISTS uq_users_username_lower ON users (lower(username));`
- 注册查重与登录查询统一改为 `WHERE lower(username) = lower(:input)`。
- 保留原有 `UNIQUE(username)` 约束不动。

理由：函数索引不依赖扩展、不改变存储值（保留用户输入的大小写用于展示），迁移与回滚都只是加/删一个索引。替代方案 `citext` 需要 `CREATE EXTENSION`，替代方案「统一存小写」会丢失展示大小写；两者都更重。两个唯一约束并存只多一个索引的写开销，可接受。

### 4. 登录保持宽松长度并做规范化

`LoginRequest` 仍为 1–80，trim + NFKC + 小写比较，不套用注册的字符集规则。理由：存量账号可能不满足新规则，且登录侧收紧长度不能带来安全收益（统一 401 已避免枚举）。限流 key `login:{ip}:{lower(username)}` 同步小写化，避免大小写变体绕过失败计数。

### 5. 数据库不新增 CHECK，规则由应用层统一执行

SQL 迁移只加唯一索引。理由：长度与字符集规则涉及 NFKC，SQL CHECK 难以等价表达；应用层已是唯一写入口，测试覆盖正则边界即可。代价是直接写库的脚本可绕过规则，可接受。

### 6. 前端复用同一规则并用码点计数

`RegisterPage` 用自定义 validator：`Array.from(value).length` 计长度、同一正则校验字符集，提示文案与后端一致。由于允许字符均为 BMP 单码元，`value.length` 与实际码点相等，但用 `Array.from` 可防止未来放宽字符集时的隐性偏差。

## Risks / Trade-offs

- `lower(username)` 依赖数据库 locale，非 ASCII 大小写折叠可能不一致 → 允许集只有 ASCII 有大小写，汉字不受影响；测试覆盖 ASCII 大小写即可。
- NFKC 可能改变长度（如兼容字符展开），极端输入规范化后越界 → 校验放在规范化之后，行为确定。
- 部署期间若有大小写变体并发注册，索引创建可能失败 → 迁移先执行冲突检查查询，失败时按提示处理后再建索引；当前数据量下风险极低。
- 前后端各维护一份正则，存在漂移风险 → 文案与规则在同一变更内更新，后端用例覆盖全部边界；前端规则用于即时反馈，后端仍是权威校验。
- 保留旧唯一约束会多占一个索引 → 写放大可忽略，换取迁移无需触碰既有约束，回滚更简单。

## Migration Plan

1. 执行冲突检查：
   `SELECT lower(username), count(*) FROM users GROUP BY 1 HAVING count(*) > 1;` 预期为空。
2. 执行 `002_username_rules.sql`（幂等，可重复运行）。
3. 重启后端，构建并发布前端。
4. 回滚：删除 `uq_users_username_lower` 索引并回退应用版本；无数据迁移，存量账号始终可用。
