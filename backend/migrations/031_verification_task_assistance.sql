-- 人工核验任务补两列：受阻原因与关联的待补充事项。
-- 无接口的核验源自动派发任务时写这两列，界面上才知道这条任务为什么来、处理完该回到哪一条。
-- 契约把这组列列在平台组名下，但表与模型在数据组；两边都用 IF NOT EXISTS，谁先执行都行。
ALTER TABLE verification_tasks ADD COLUMN IF NOT EXISTS reason_code varchar(40);
ALTER TABLE verification_tasks ADD COLUMN IF NOT EXISTS assistance_id varchar(32);
CREATE INDEX IF NOT EXISTS ix_verification_tasks_assistance_id ON verification_tasks (assistance_id);
