-- 线索的融合字段与运行的审查方式说明。全新的库建表时已经有了，这里等于空操作。
ALTER TABLE findings ADD COLUMN IF NOT EXISTS rule_strength varchar(10) NOT NULL DEFAULT 'weak';
ALTER TABLE findings ADD COLUMN IF NOT EXISTS model_grade varchar(20);
ALTER TABLE findings ADD COLUMN IF NOT EXISTS model_confidence double precision;
ALTER TABLE findings ADD COLUMN IF NOT EXISTS model_reason text;
ALTER TABLE findings ADD COLUMN IF NOT EXISTS citation_passed boolean;
ALTER TABLE findings ADD COLUMN IF NOT EXISTS citation_note varchar(200);
ALTER TABLE findings ADD COLUMN IF NOT EXISTS fusion_decision varchar(100);
ALTER TABLE findings ADD COLUMN IF NOT EXISTS channel varchar(20) NOT NULL DEFAULT 'finding';
ALTER TABLE findings ADD COLUMN IF NOT EXISTS excluded_reason varchar(200);
ALTER TABLE runs ADD COLUMN IF NOT EXISTS mode_reason varchar(200);
