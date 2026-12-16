-- 项目级分析开关：默认保持既有行为，只影响后续新运行。
-- 使用 IF NOT EXISTS，迁移在已被手工补列或重复执行时仍然安全。
ALTER TABLE projects ADD COLUMN IF NOT EXISTS rule_analysis_enabled BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS knowledge_recall_enabled BOOLEAN NOT NULL DEFAULT TRUE;

-- 新库先经 ORM 建表时列已经存在，上面的 IF NOT EXISTS 不会补服务端默认值与约束，须单独幂等补齐。
ALTER TABLE projects ALTER COLUMN rule_analysis_enabled SET DEFAULT TRUE;
ALTER TABLE projects ALTER COLUMN knowledge_recall_enabled SET DEFAULT TRUE;
UPDATE projects SET rule_analysis_enabled = TRUE WHERE rule_analysis_enabled IS NULL;
UPDATE projects SET knowledge_recall_enabled = TRUE WHERE knowledge_recall_enabled IS NULL;
ALTER TABLE projects ALTER COLUMN rule_analysis_enabled SET NOT NULL;
ALTER TABLE projects ALTER COLUMN knowledge_recall_enabled SET NOT NULL;
