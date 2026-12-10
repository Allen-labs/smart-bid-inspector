-- 内置账号改名后，历史记录里的显示名快照一并更正。
-- 网络策略、核验源配置、凭据里存的是“谁改的”的显示名；047 只改了账号表，
-- 这些快照还留着旧名，界面上会显示出不该出现的字样。按旧名→新名逐条更正，只动完全相同的值。

UPDATE network_policies SET updated_by = '系统管理员' WHERE updated_by = '演示管理员';
UPDATE verifier_configs SET updated_by = '系统管理员' WHERE updated_by = '演示管理员';
UPDATE credentials SET created_by = '系统管理员' WHERE created_by = '演示管理员';

-- 审计记录里的 actor 同样按旧名更正（用户名与显示名两列都存着）
UPDATE audit_logs SET username = '系统管理员' WHERE username = '演示管理员';
