-- 分段挂到知识条目与版本上：新的知识库按条目与版本检索，旧的 /api/kb/* 仍然按文档检索，两者共用这张表。
-- 新条目不再建 kb_documents 行，所以 document_id 要能为空。
ALTER TABLE kb_chunks ADD COLUMN IF NOT EXISTS item_id varchar(32);
ALTER TABLE kb_chunks ADD COLUMN IF NOT EXISTS version_id varchar(32);
ALTER TABLE kb_chunks ADD COLUMN IF NOT EXISTS layer varchar(20);
ALTER TABLE kb_chunks ADD COLUMN IF NOT EXISTS domain varchar(60);
ALTER TABLE kb_chunks ALTER COLUMN document_id DROP NOT NULL;
