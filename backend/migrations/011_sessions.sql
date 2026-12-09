-- 登录会话。Cookie 里是随机令牌，库里只存它的哈希（token_hash），库被读走也换不出可用的 Cookie。
CREATE TABLE IF NOT EXISTS sessions (
    id varchar(32) PRIMARY KEY,
    user_id varchar(32) NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token_hash varchar(64) NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    ip varchar(64),
    user_agent varchar(300)
);
CREATE INDEX IF NOT EXISTS ix_sessions_user_id ON sessions (user_id);
