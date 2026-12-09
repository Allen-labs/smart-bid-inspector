-- 双人复核申请：改判线索等级、导出未脱敏报告、修改全局规则与法规、放宽联网限制。
-- 状态 pending 待确认、approved 已确认、rejected 已拒绝、applied 已生效。
CREATE TABLE IF NOT EXISTS approvals (
    id varchar(32) PRIMARY KEY,
    action_type varchar(30) NOT NULL,
    object_type varchar(30) NOT NULL,
    object_id varchar(32) NOT NULL,
    payload json NOT NULL DEFAULT '{}'::json,
    status varchar(20) NOT NULL DEFAULT 'pending',
    requested_by varchar(32) NOT NULL,
    decided_by varchar(32),
    decided_at timestamptz,
    note text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_approvals_action_type ON approvals (action_type);
CREATE INDEX IF NOT EXISTS ix_approvals_object_id ON approvals (object_id);
CREATE INDEX IF NOT EXISTS ix_approvals_status ON approvals (status);
