-- 未脱敏导出的一次性下载凭证：第二人确认后签发，10 分钟内有效，用一次即作废。
CREATE TABLE IF NOT EXISTS export_tokens (
    id varchar(32) PRIMARY KEY,
    run_id varchar(32) NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    user_id varchar(32) NOT NULL,
    approval_id varchar(32),
    expires_at timestamptz NOT NULL,
    used_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_export_tokens_run_id ON export_tokens (run_id);
CREATE INDEX IF NOT EXISTS ix_export_tokens_run_user ON export_tokens (run_id, user_id);
