-- 项目业务属性：行业与归口分组。
-- 背景：列表里的“行业”列只有内置项目有值，真实项目一律显示“通用”，
-- 等于这一列对真实数据没有信息。演示数据集与新建项目都要能带这两项。

ALTER TABLE projects ADD COLUMN IF NOT EXISTS industry VARCHAR(30);
ALTER TABLE projects ADD COLUMN IF NOT EXISTS group_name VARCHAR(50);

-- 回填：按既有项目名归到相近行业，只为让老数据在列表里不空白；不改变任何结论
UPDATE projects SET industry = 'lighting'
 WHERE industry IS NULL AND (name LIKE '%路灯%' OR name LIKE '%照明%');
UPDATE projects SET industry = 'it_equipment'
 WHERE industry IS NULL AND (name LIKE '%电脑%' OR name LIKE '%终端%' OR name LIKE '%办公设备%' OR name LIKE '%服务器%');
UPDATE projects SET industry = 'property_service'
 WHERE industry IS NULL AND (name LIKE '%物业%' OR name LIKE '%安保%' OR name LIKE '%保洁%');
UPDATE projects SET industry = 'repair_works'
 WHERE industry IS NULL AND (name LIKE '%维修%' OR name LIKE '%改造%' OR name LIKE '%修缮%' OR name LIKE '%工程%');
