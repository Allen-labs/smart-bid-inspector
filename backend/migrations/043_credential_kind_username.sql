-- 凭据类型与账号型凭据的用户名。API 密钥型 username 为空；账号型 secret 存密码。
ALTER TABLE credentials ADD COLUMN IF NOT EXISTS kind VARCHAR(20) NOT NULL DEFAULT 'api_key';
ALTER TABLE credentials ADD COLUMN IF NOT EXISTS username VARCHAR(200);
