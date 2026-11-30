-- Rano网优助手教学库：用户、文档、会话、父块
-- 只保留 RAG 智能体闭环所需的最小表结构。

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(160) NOT NULL UNIQUE,
    display_name VARCHAR(100),
    status VARCHAR(30) NOT NULL DEFAULT 'active',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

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
    CONSTRAINT chk_documents_type CHECK (
        doc_type IN ('manual', 'fault_guide', 'inspection', 'faq')
    )
);

INSERT INTO documents (
    id, name, doc_name, doc_type, source, description,
    version, updated_at, applicable_scope, highlights
)
VALUES
(1, 'Rano 覆盖优化手册', 'rano_coverage_optimization.md', 'manual',
 'Rano 真实资料', '覆盖基础、弱覆盖优化方法与场景化处理。',
 '2026.6', DATE '2026-06-30', '5G 覆盖与弱覆盖优化',
 ARRAY['覆盖基础', '弱覆盖优化', '场景分析']),
(2, 'Rano 容量优化手册', 'rano_capacity_optimization.md', 'manual',
 'Rano 真实资料', '容量基础、PRB 利用率与扩容优化方法。',
 '2026.6', DATE '2026-06-30', '5G 容量与负荷优化',
 ARRAY['容量基础', 'PRB 利用率', '扩容优化']),
(3, 'Rano 基础性能指标优化手册', 'rano_kpi_optimization.md', 'inspection',
 'Rano 真实资料', '切换、接通、掉线等基础性能指标优化。',
 '2026.6', DATE '2026-06-30', '5G KPI 监控与劣化处理',
 ARRAY['切换成功率', '接通率', '掉线率'])
ON CONFLICT (id) DO NOTHING;

SELECT setval(pg_get_serial_sequence('documents', 'id'), 3, true);

CREATE TABLE IF NOT EXISTS chat_threads (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL,
    title VARCHAR(200) NOT NULL DEFAULT '新会话',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_chat_threads_user_updated
    ON chat_threads(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS parent_chunks (
    id UUID PRIMARY KEY,
    doc_id BIGINT NOT NULL,
    doc_name VARCHAR(300) NOT NULL,
    section_path TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    content TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_parent_chunks_doc
    ON parent_chunks(doc_id);

CREATE TABLE IF NOT EXISTS rano_plans (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL,
    plan_name VARCHAR(120) NOT NULL,
    scenario VARCHAR(120),
    summary TEXT,
    user_profile JSONB NOT NULL DEFAULT '{}'::jsonb,
    item_count INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(30) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_rano_plans_status CHECK (status IN ('draft', 'confirmed'))
);

CREATE TABLE IF NOT EXISTS rano_plan_items (
    id UUID PRIMARY KEY,
    plan_id UUID NOT NULL REFERENCES rano_plans(id) ON DELETE CASCADE,
    doc_id BIGINT NOT NULL REFERENCES documents(id),
    priority INTEGER NOT NULL DEFAULT 1,
    recommendation_reason TEXT,
    action TEXT,
    expected_effect TEXT,
    status VARCHAR(30) NOT NULL DEFAULT 'draft',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_rano_plan_items_plan_doc UNIQUE (plan_id, doc_id),
    CONSTRAINT chk_rano_plan_items_status CHECK (status IN ('draft', 'confirmed'))
);

CREATE INDEX IF NOT EXISTS idx_rano_plans_user_updated
    ON rano_plans(user_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_rano_plan_items_plan
    ON rano_plan_items(plan_id);

COMMENT ON TABLE documents IS '网优知识文档元数据';
COMMENT ON TABLE parent_chunks IS '用于完整上下文与引用展示的父知识块';
COMMENT ON COLUMN parent_chunks.doc_id IS '关联的网优文档主键';
COMMENT ON TABLE rano_plans IS '用户网优方案';
COMMENT ON TABLE rano_plan_items IS '网优方案中的文档与建议动作';
