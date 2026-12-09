-- 沉淀候选：项目里发现的新规则、误报模式、更好的改法，建议沉淀到领域知识或公用知识；通过后生成待审条目。
CREATE TABLE IF NOT EXISTS knowledge_promotions (
    id varchar(32) PRIMARY KEY,
    source_type varchar(40) NOT NULL,
    source_id varchar(32),
    project_id varchar(32),
    proposed_layer varchar(20) NOT NULL DEFAULT 'domain',
    proposed_collection varchar(20) NOT NULL DEFAULT 'rule',
    content text NOT NULL DEFAULT '',
    note text NOT NULL DEFAULT '',
    status varchar(20) NOT NULL DEFAULT 'pending',
    created_by varchar(50),
    decided_by varchar(50),
    decided_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    item_id varchar(32),
    title varchar(300) NOT NULL DEFAULT '',
    source varchar(300),
    extra json NOT NULL DEFAULT '{}'::json
);
