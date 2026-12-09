-- 核验源的接口地址：留空用注册表里的官方地址，换代理或网关时填这里
ALTER TABLE verifier_configs ADD COLUMN IF NOT EXISTS base_url VARCHAR(500);
