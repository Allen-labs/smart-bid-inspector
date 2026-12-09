-- 审核记录：谁、什么时候、对哪一版、什么决定。起草与审核分离，审核人不能是起草人。
CREATE TABLE IF NOT EXISTS knowledge_reviews (
    id varchar(32) PRIMARY KEY,
    item_id varchar(32) NOT NULL REFERENCES knowledge_items(id) ON DELETE CASCADE,
    version_id varchar(32) NOT NULL,
    decision varchar(20) NOT NULL,
    note text NOT NULL DEFAULT '',
    reviewer varchar(50),
    at timestamptz NOT NULL DEFAULT now()
);
