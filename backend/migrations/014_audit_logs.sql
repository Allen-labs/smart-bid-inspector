-- 审计记录：只追加写，不修改不删除。before 与 after 在写入前已脱敏。
CREATE TABLE IF NOT EXISTS audit_logs (
    id serial PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT now(),
    user_id varchar(32),
    username varchar(64),
    action varchar(60) NOT NULL,
    object_type varchar(30),
    object_id varchar(32),
    before json,
    after json,
    result varchar(20) NOT NULL DEFAULT 'success',
    ip varchar(64)
);
CREATE INDEX IF NOT EXISTS ix_audit_logs_at ON audit_logs (at);
CREATE INDEX IF NOT EXISTS ix_audit_logs_user_id ON audit_logs (user_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_action ON audit_logs (action);
CREATE INDEX IF NOT EXISTS ix_audit_logs_object_type ON audit_logs (object_type);
CREATE INDEX IF NOT EXISTS ix_audit_logs_object_id ON audit_logs (object_id);
