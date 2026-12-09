-- 外部数据：核验源配置、凭据、一键核验任务与事实、待补充事项、自动更新、通知、联网策略。
-- 表名与列名与 app/external/models.py 一致；全新的库由建表语句建好后这里等于空操作。
CREATE TABLE IF NOT EXISTS verifier_configs (
  id varchar(64) PRIMARY KEY,
  enabled boolean NOT NULL DEFAULT true,
  mode varchar(20) NOT NULL DEFAULT 'off',
  refresh_interval_days integer NOT NULL DEFAULT 30,
  column_map json NOT NULL DEFAULT '{}'::json,
  updated_by varchar(50),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS credentials (
  id varchar(32) PRIMARY KEY,
  verifier_id varchar(64) NOT NULL,
  label varchar(200) NOT NULL,
  secret_enc text NOT NULL,
  masked varchar(64) NOT NULL,
  expires_at timestamptz,
  revoked_at timestamptz,
  created_by varchar(50),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_credentials_verifier_id ON credentials (verifier_id);

CREATE TABLE IF NOT EXISTS verification_jobs (
  id varchar(32) PRIMARY KEY,
  project_id varchar(32) NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  status varchar(20) NOT NULL DEFAULT 'queued',
  total integer NOT NULL DEFAULT 0,
  done integer NOT NULL DEFAULT 0,
  dry_run boolean NOT NULL DEFAULT false,
  created_by varchar(50),
  started_at timestamptz,
  finished_at timestamptz,
  error text,
  results json NOT NULL DEFAULT '[]'::json
);
CREATE INDEX IF NOT EXISTS ix_verification_jobs_project_id ON verification_jobs (project_id);

CREATE TABLE IF NOT EXISTS external_facts (
  id varchar(32) PRIMARY KEY,
  project_id varchar(32) NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  bidder_id varchar(32) NOT NULL,
  verifier_id varchar(64) NOT NULL,
  level varchar(20) NOT NULL,
  source varchar(300) NOT NULL DEFAULT '',
  queried_at timestamptz NOT NULL DEFAULT now(),
  data_as_of varchar(40),
  facts json NOT NULL DEFAULT '{}'::json,
  blocked_reason varchar(40),
  job_id varchar(32)
);
CREATE INDEX IF NOT EXISTS ix_external_facts_project_id ON external_facts (project_id);
CREATE INDEX IF NOT EXISTS ix_external_facts_bidder_id ON external_facts (bidder_id);
CREATE INDEX IF NOT EXISTS ix_external_facts_verifier_id ON external_facts (verifier_id);
CREATE INDEX IF NOT EXISTS ix_external_facts_job_id ON external_facts (job_id);

CREATE TABLE IF NOT EXISTS assistance_requests (
  id varchar(32) PRIMARY KEY,
  project_id varchar(32) NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  kind varchar(20) NOT NULL DEFAULT 'blocked',
  reason_code varchar(40) NOT NULL,
  title varchar(300) NOT NULL,
  impact integer NOT NULL DEFAULT 1,
  status varchar(20) NOT NULL DEFAULT 'open',
  assignee varchar(50),
  resolution text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  detail text NOT NULL DEFAULT '',
  what_is_needed text NOT NULL DEFAULT '',
  alternatives json NOT NULL DEFAULT '[]'::json,
  blocked_item varchar(200) NOT NULL DEFAULT '',
  verifier_id varchar(64),
  subjects json NOT NULL DEFAULT '[]'::json,
  secret_ref varchar(32)
);
CREATE INDEX IF NOT EXISTS ix_assistance_requests_project_id ON assistance_requests (project_id);
CREATE INDEX IF NOT EXISTS ix_assistance_requests_verifier_id ON assistance_requests (verifier_id);

CREATE TABLE IF NOT EXISTS refresh_plans (
  id varchar(32) PRIMARY KEY,
  verifier_id varchar(64) NOT NULL,
  project_id varchar(32),
  interval_days integer NOT NULL DEFAULT 7,
  enabled boolean NOT NULL DEFAULT true,
  last_run_at timestamptz,
  next_run_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_refresh_plans_verifier_id ON refresh_plans (verifier_id);
CREATE INDEX IF NOT EXISTS ix_refresh_plans_project_id ON refresh_plans (project_id);

CREATE TABLE IF NOT EXISTS refresh_runs (
  id varchar(32) PRIMARY KEY,
  plan_id varchar(32) NOT NULL REFERENCES refresh_plans (id) ON DELETE CASCADE,
  status varchar(20) NOT NULL DEFAULT 'running',
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  stats json NOT NULL DEFAULT '{}'::json,
  error text
);
CREATE INDEX IF NOT EXISTS ix_refresh_runs_plan_id ON refresh_runs (plan_id);

CREATE TABLE IF NOT EXISTS notification_channels (
  id varchar(32) PRIMARY KEY,
  kind varchar(20) NOT NULL,
  name varchar(100) NOT NULL,
  config_enc text NOT NULL DEFAULT '',
  enabled boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS notifications (
  id varchar(32) PRIMARY KEY,
  user_id varchar(32),
  event varchar(60) NOT NULL,
  title varchar(200) NOT NULL,
  body text NOT NULL DEFAULT '',
  link varchar(300) NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  read_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_notifications_user_id ON notifications (user_id);
CREATE INDEX IF NOT EXISTS ix_notifications_event ON notifications (event);

CREATE TABLE IF NOT EXISTS network_policies (
  id varchar(32) PRIMARY KEY,
  scope varchar(20) NOT NULL,
  project_id varchar(32),
  mode varchar(20) NOT NULL DEFAULT 'restricted',
  updated_by varchar(50),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_network_policies_project_id ON network_policies (project_id);
