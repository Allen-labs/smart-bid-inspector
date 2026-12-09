-- 项目表的负责人、指定复核人、示例标记、归档时间；线索表的复核人姓名。
-- 全新的库建表时已经有了，这里等于空操作。
ALTER TABLE projects ADD COLUMN IF NOT EXISTS owner_id varchar(32);
ALTER TABLE projects ADD COLUMN IF NOT EXISTS reviewer_id varchar(32);
ALTER TABLE projects ADD COLUMN IF NOT EXISTS is_sample boolean NOT NULL DEFAULT false;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS archived_at timestamptz;
CREATE INDEX IF NOT EXISTS ix_projects_owner_id ON projects (owner_id);
ALTER TABLE findings ADD COLUMN IF NOT EXISTS reviewer_name varchar(50);
