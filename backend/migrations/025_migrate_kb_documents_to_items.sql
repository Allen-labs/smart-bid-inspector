-- 旧的知识文档迁成条目：一篇文档一个条目、一个版本，分段改挂到条目与版本上。
-- 条目编号与版本编号都由文档编号推出来，重复执行不会产生第二份；原有的 35 篇规则文档原样保留。
-- 层级：来自领域包（source 以 packs/ 开头）的规则算领域知识，其余算公用知识。
INSERT INTO knowledge_items (
    id, collection, layer, domain, project_id, title, source, source_url, legal_level,
    effective_from, effective_to, wording, credibility, status, current_version_id, published_version_id,
    replaced_by, created_by, reviewed_by, published_at, created_at, updated_at,
    strength, enabled, hit_count, project_kind, origin, needs_recheck, recheck_reason
)
SELECT
    md5('kbi:' || d.id),
    d.collection,
    CASE WHEN d.collection = 'rule' AND d.source LIKE 'packs/%' THEN 'domain' ELSE 'shared' END,
    CASE WHEN d.source LIKE 'packs/lighting-maintenance/%' THEN 'lighting-maintenance' ELSE NULL END,
    NULL,
    d.title,
    d.source,
    NULL,
    d.legal_level,
    d.effective_from,
    d.effective_to,
    NULL,
    NULL,
    CASE WHEN d.status = 'published' THEN 'published' WHEN d.status = 'deprecated' THEN 'deprecated' ELSE 'draft' END,
    md5('kbv:' || d.id),
    CASE WHEN d.status IN ('published', 'deprecated') THEN md5('kbv:' || d.id) ELSE NULL END,
    NULL,
    NULL,
    NULL,
    NULL,
    d.created_at,
    d.created_at,
    'weak',
    true,
    0,
    NULL,
    CASE
        WHEN d.collection = 'rule' THEN 'seed:rule:' || COALESCE(
            (SELECT c.clause_no FROM kb_chunks c
             WHERE c.document_id = d.id AND c.clause_no IS NOT NULL ORDER BY c.id LIMIT 1),
            'legacy:' || d.id)
        ELSE 'legacy:' || d.id
    END,
    false,
    NULL
FROM kb_documents d
WHERE NOT EXISTS (SELECT 1 FROM knowledge_items k WHERE k.id = md5('kbi:' || d.id));

INSERT INTO knowledge_versions (
    id, item_id, version_no, content, file_id, embedding_status, created_by, created_at, state, scope
)
SELECT
    md5('kbv:' || d.id),
    md5('kbi:' || d.id),
    1,
    COALESCE((SELECT string_agg(c.text, E'\n' ORDER BY c.id) FROM kb_chunks c WHERE c.document_id = d.id), ''),
    d.storage_path,
    'skipped',
    NULL,
    d.created_at,
    CASE WHEN d.status IN ('published', 'deprecated') THEN 'published' ELSE 'draft' END,
    'domain'
FROM kb_documents d
WHERE NOT EXISTS (SELECT 1 FROM knowledge_versions v WHERE v.id = md5('kbv:' || d.id));

UPDATE kb_chunks c
SET item_id = md5('kbi:' || c.document_id),
    version_id = md5('kbv:' || c.document_id),
    layer = (SELECT k.layer FROM knowledge_items k WHERE k.id = md5('kbi:' || c.document_id)),
    domain = (SELECT k.domain FROM knowledge_items k WHERE k.id = md5('kbi:' || c.document_id))
WHERE c.document_id IS NOT NULL AND c.item_id IS NULL;
