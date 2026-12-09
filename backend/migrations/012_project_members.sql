-- 项目成员：经办人与复核人只能看自己是成员的项目。role_in_project 取 owner、member、reviewer。
CREATE TABLE IF NOT EXISTS project_members (
    project_id varchar(32) NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    user_id varchar(32) NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    role_in_project varchar(20) NOT NULL DEFAULT 'member',
    PRIMARY KEY (project_id, user_id)
);
CREATE INDEX IF NOT EXISTS ix_project_members_user_id ON project_members (user_id);
