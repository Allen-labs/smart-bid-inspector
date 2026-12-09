-- 助手会话、消息、技能、MCP 服务
CREATE TABLE IF NOT EXISTS assistant_conversations (
    id VARCHAR(32) PRIMARY KEY,
    user_id VARCHAR(32),
    title VARCHAR(120) NOT NULL DEFAULT '新的对话',
    project_id VARCHAR(32),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_assistant_conversations_user_id ON assistant_conversations (user_id);

CREATE TABLE IF NOT EXISTS assistant_messages (
    id SERIAL PRIMARY KEY,
    conversation_id VARCHAR(32) NOT NULL REFERENCES assistant_conversations (id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    tools JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_assistant_messages_conversation_id ON assistant_messages (conversation_id);

CREATE TABLE IF NOT EXISTS assistant_skills (
    key VARCHAR(64) PRIMARY KEY,
    name VARCHAR(80) NOT NULL,
    description VARCHAR(300) NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    builtin BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS mcp_servers (
    id VARCHAR(32) PRIMARY KEY,
    name VARCHAR(80) NOT NULL,
    url VARCHAR(500) NOT NULL,
    transport VARCHAR(20) NOT NULL DEFAULT 'streamable_http',
    headers_enc TEXT,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    status VARCHAR(20) NOT NULL DEFAULT 'unchecked',
    status_detail VARCHAR(300),
    tools JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_by VARCHAR(50),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
