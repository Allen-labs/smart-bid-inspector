-- 项目所属行业的键统一成一种写法（与新建项目时的选项一致）；早期数据里的旧键改过来
UPDATE projects SET industry = 'it_equipment' WHERE industry = 'it';
UPDATE projects SET industry = 'property_service' WHERE industry = 'property';
UPDATE projects SET industry = 'repair_works' WHERE industry = 'construction';
