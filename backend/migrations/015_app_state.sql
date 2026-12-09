-- 原来放在进程里的状态：登录限速、核验源限流窗口与结果缓存、取消标记。重启后不丢。
-- expires_at 让带有效期的状态在重启后自己失效，不用额外清理任务。
CREATE TABLE IF NOT EXISTS app_state (
    key varchar(120) PRIMARY KEY,
    value json NOT NULL DEFAULT '{}'::json,
    updated_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_app_state_expires_at ON app_state (expires_at);
