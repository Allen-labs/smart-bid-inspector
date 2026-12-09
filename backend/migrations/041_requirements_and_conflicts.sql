-- 招标要求清单：要求与要求之间的矛盾。表名与列名与 app/models.py 的 Requirement / RequirementConflict 一致；
-- 全新的库由建表语句建好后这里等于空操作。
CREATE TABLE IF NOT EXISTS requirements (
  id varchar(32) PRIMARY KEY,
  project_id varchar(32) NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  document_id varchar(32) NOT NULL DEFAULT '',
  kind varchar(20) NOT NULL DEFAULT '',
  marker varchar(10),
  text text NOT NULL DEFAULT '',
  consequence varchar(100),
  page_no integer NOT NULL DEFAULT 1,
  bbox json,
  priority integer,
  source varchar(10) NOT NULL DEFAULT 'extracted',
  edited boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_requirements_project_id ON requirements (project_id);
CREATE INDEX IF NOT EXISTS ix_requirements_document_id ON requirements (document_id);
CREATE INDEX IF NOT EXISTS ix_requirements_kind ON requirements (kind);

CREATE TABLE IF NOT EXISTS requirement_conflicts (
  id varchar(32) PRIMARY KEY,
  project_id varchar(32) NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  kind varchar(30) NOT NULL,
  requirement_ids json NOT NULL DEFAULT '[]'::json,
  detail text NOT NULL DEFAULT '',
  status varchar(10) NOT NULL DEFAULT 'open',
  note text NOT NULL DEFAULT '',
  resolved_by varchar(50),
  resolved_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_requirement_conflicts_project_id ON requirement_conflicts (project_id);
CREATE INDEX IF NOT EXISTS ix_requirement_conflicts_kind ON requirement_conflicts (kind);
CREATE INDEX IF NOT EXISTS ix_requirement_conflicts_status ON requirement_conflicts (status);
