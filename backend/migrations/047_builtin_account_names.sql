-- 内置账号的显示名去掉“演示”两个字。
-- 背景：显示名会出现在项目的经办人、报告的编制人这些给人看的位置，界面上不该出现这类字样。
-- 只改这四个内置账号、而且只改还是默认名字的行；用户自己改过名字的不动。

UPDATE users SET display_name = '系统管理员' WHERE username = 'demo-admin' AND display_name = '演示管理员';
UPDATE users SET display_name = '经办人员' WHERE username = 'demo-operator' AND display_name = '演示经办人';
UPDATE users SET display_name = '复核人员' WHERE username = 'demo-reviewer' AND display_name = '演示复核人';
UPDATE users SET display_name = '查看账号' WHERE username = 'demo-leader' AND display_name = '演示领导';
