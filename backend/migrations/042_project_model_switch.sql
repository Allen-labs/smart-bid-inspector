-- 项目级：这次分析要不要用模型研判。默认开，行为与之前一致。
ALTER TABLE projects ADD COLUMN IF NOT EXISTS model_judgement_enabled BOOLEAN NOT NULL DEFAULT TRUE;
