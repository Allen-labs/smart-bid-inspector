-- 早期用建表语句直接建的库没有这两列：补齐。全新的库建表时已经有了，这里等于空操作。
ALTER TABLE findings ADD COLUMN IF NOT EXISTS fact TEXT NOT NULL DEFAULT '';
ALTER TABLE documents ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;
