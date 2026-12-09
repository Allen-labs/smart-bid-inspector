-- 用户、角色、角色权限。八个内置角色与权限矩阵由 app/auth/service.py 在首次启动时幂等写入，这里只建表。
CREATE TABLE IF NOT EXISTS users (
    id varchar(32) PRIMARY KEY,
    username varchar(64) NOT NULL UNIQUE,
    display_name varchar(100) NOT NULL,
    password_hash varchar(255) NOT NULL,
    role varchar(32) NOT NULL,
    disabled boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_login_at timestamptz,
    created_by varchar(32),
    demo boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS ix_users_role ON users (role);

CREATE TABLE IF NOT EXISTS roles (
    code varchar(32) PRIMARY KEY,
    name varchar(50) NOT NULL,
    description varchar(200) NOT NULL DEFAULT '',
    built_in boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_code varchar(32) NOT NULL REFERENCES roles (code) ON DELETE CASCADE,
    permission varchar(64) NOT NULL,
    PRIMARY KEY (role_code, permission)
);
