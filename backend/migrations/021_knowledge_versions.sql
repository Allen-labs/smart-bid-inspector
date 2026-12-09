-- 条目的版本。已发布的版本不修改，改内容发新版本；规则条目的可执行属性放在 content 里（与规则包同结构的 YAML）。
-- state：draft 草稿、pending 待审、approved 已审核通过、published 已发布、superseded 已被新版本替代。
CREATE TABLE IF NOT EXISTS knowledge_versions (
    id varchar(32) PRIMARY KEY,
    item_id varchar(32) NOT NULL REFERENCES knowledge_items(id) ON DELETE CASCADE,
    version_no integer NOT NULL DEFAULT 1,
    content text NOT NULL DEFAULT '',
    file_id varchar(400),
    embedding_status varchar(20) NOT NULL DEFAULT 'pending',
    created_by varchar(50),
    created_at timestamptz NOT NULL DEFAULT now(),
    state varchar(20) NOT NULL DEFAULT 'draft',
    scope varchar(20) NOT NULL DEFAULT 'domain',
    CONSTRAINT uq_knowledge_versions_item_no UNIQUE (item_id, version_no)
);
