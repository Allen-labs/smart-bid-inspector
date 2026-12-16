-- 规则模板：多组规则开关与强度方案，可按项目加载；项目未指定时使用标准规则库状态。
ALTER TABLE projects ADD COLUMN IF NOT EXISTS rule_template_id VARCHAR(32);

CREATE TABLE IF NOT EXISTS rule_templates (
    id VARCHAR(32) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    rules JSONB NOT NULL DEFAULT '{}'::jsonb,
    builtin BOOLEAN NOT NULL DEFAULT FALSE,
    created_by VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
