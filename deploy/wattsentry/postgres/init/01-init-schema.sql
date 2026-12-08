-- WattSentry 储能运维知识库：业务表结构
-- 首次创建数据卷时由 postgres 容器自动执行。
-- 向量数据写入 Milvus 的 wattsentry_docs 集合；LangGraph checkpoint 表由应用启动时创建。

BEGIN;

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(160) NOT NULL UNIQUE,
    display_name VARCHAR(100),
    password_hash TEXT,
    role VARCHAR(30) NOT NULL DEFAULT 'user',
    last_login_at TIMESTAMP WITH TIME ZONE,
    status VARCHAR(30) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    email_verified_at TIMESTAMP WITH TIME ZONE,
    token_version INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT chk_users_status CHECK (status IN ('active', 'disabled'))
);

-- 登录标识大小写不敏感；与 migrations/002_username_rules.sql 保持一致
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_username_lower ON users (lower(username));

-- 账号恢复令牌；与 migrations/003_account_recovery.sql 保持一致
CREATE TABLE IF NOT EXISTS auth_email_tokens (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose VARCHAR(30) NOT NULL,
    token_hash VARCHAR(64) NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    used_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_auth_email_tokens_hash
    ON auth_email_tokens (token_hash);
CREATE INDEX IF NOT EXISTS idx_auth_email_tokens_user_purpose
    ON auth_email_tokens (user_id, purpose);

INSERT INTO users (id, username, email, display_name)
VALUES (1, 'demo', 'demo@example.com', '演示用户')
ON CONFLICT (id) DO NOTHING;

SELECT setval(pg_get_serial_sequence('users', 'id'), 1, true);

CREATE TABLE IF NOT EXISTS documents (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    doc_name VARCHAR(300) NOT NULL,
    doc_type VARCHAR(50) NOT NULL,
    source VARCHAR(120) NOT NULL,
    image_url TEXT,
    description TEXT,
    version VARCHAR(50),
    updated_at DATE,
    applicable_scope VARCHAR(300),
    highlights TEXT[],
    status VARCHAR(30) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_documents_doc_name UNIQUE (doc_name),
    CONSTRAINT chk_documents_type CHECK (
        doc_type IN ('manual', 'fault_guide', 'inspection', 'faq')
    ),
    CONSTRAINT chk_documents_status CHECK (
        status IN ('active', 'archived')
    )
);

CREATE INDEX IF NOT EXISTS idx_documents_type_status
    ON documents (doc_type, status, id);

CREATE TABLE IF NOT EXISTS chat_threads (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL,
    title VARCHAR(200) NOT NULL DEFAULT '新会话',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_chat_threads_user_updated
    ON chat_threads (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS parent_chunks (
    id UUID PRIMARY KEY,
    doc_id BIGINT NOT NULL,
    doc_name VARCHAR(300) NOT NULL,
    section_path TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    content TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_parent_chunks_doc
    ON parent_chunks (doc_id);

CREATE TABLE IF NOT EXISTS ops_plans (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL,
    plan_name VARCHAR(120) NOT NULL,
    scenario VARCHAR(120),
    summary TEXT,
    user_profile JSONB NOT NULL DEFAULT '{}'::jsonb,
    item_count INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(30) NOT NULL DEFAULT 'draft',
    idempotency_key VARCHAR(80),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_ops_plans_status CHECK (status IN ('draft', 'confirmed')),
    CONSTRAINT chk_ops_plans_item_count CHECK (item_count >= 0)
);

CREATE INDEX IF NOT EXISTS idx_ops_plans_user_updated
    ON ops_plans (user_id, updated_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uk_ops_plans_idempotency_key
    ON ops_plans (idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS ops_plan_items (
    id UUID PRIMARY KEY,
    plan_id UUID NOT NULL REFERENCES ops_plans (id) ON DELETE CASCADE,
    doc_id BIGINT NOT NULL REFERENCES documents (id),
    priority INTEGER NOT NULL DEFAULT 1,
    recommendation_reason TEXT,
    action TEXT,
    expected_effect TEXT,
    status VARCHAR(30) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_ops_plan_items_plan_doc UNIQUE (plan_id, doc_id),
    CONSTRAINT chk_ops_plan_items_status CHECK (status IN ('draft', 'confirmed')),
    CONSTRAINT chk_ops_plan_items_priority CHECK (priority >= 1)
);

CREATE INDEX IF NOT EXISTS idx_ops_plan_items_plan
    ON ops_plan_items (plan_id);

COMMENT ON TABLE users IS 'WattSentry 演示用户';
COMMENT ON TABLE documents IS '储能运维知识文档元数据';
COMMENT ON TABLE chat_threads IS '用户会话元数据';
COMMENT ON TABLE parent_chunks IS '用于完整上下文与引用展示的父知识块';
COMMENT ON COLUMN parent_chunks.doc_id IS '关联的储能运维文档主键';
COMMENT ON TABLE ops_plans IS '用户储能运维处置方案';
COMMENT ON TABLE ops_plan_items IS '处置方案项，按优先级排列';

COMMIT;
