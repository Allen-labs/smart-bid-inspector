/** 外部数据：核验源、一键核验、凭据、刷新计划、联网策略、问题看板、通知。字段按《接口与数据契约》3.7、3.8。 */

export type ExternalLevel = 'live' | 'cache' | 'snapshot' | 'manual' | 'unverified'
export type VerifierMode = 'off' | 'live' | 'snapshot' | 'demo' | 'manual'
export type NetworkMode = 'offline' | 'restricted' | 'online'

/** 核验源怎么取数：本地库比对、官方接口、人工。官方无接口的核验源任何模式下都不出网。 */
export type VerifierAccess = 'local' | 'api' | 'manual'

export interface Verifier {
  id: string
  /** 契约里这一项叫 code；后端只回 code 时由客户端补到 id */
  code?: string
  name: string
  kind: string
  kind_label: string
  description?: string
  access?: VerifierAccess | string
  official_url: string
  enabled: boolean
  mode: VerifierMode
  fields: string[]
  blocked_reasons: string[]
  default_blocked_reason?: string | null
  refresh_interval_days: number | null
  /** 数据截至日期 */
  data_as_of: string | null
  has_credential: boolean
  has_official_api: boolean
  /** 我方字段 → 接口返回字段；接口返回里没映射的字段一律丢弃 */
  column_map?: Record<string, string>
  cache_ttl_hours?: number | null
  /** 受限白名单模式下出网要匹配的域名 */
  domain?: string | null
  /** 实际调用的接口地址：配过就用配的，没配就是官方地址 */
  base_url?: string | null
  updated_at?: string | null
  updated_by?: string | null
}

export interface VerifierUpdate {
  enabled?: boolean
  mode?: VerifierMode
  refresh_interval_days?: number | null
  column_map?: Record<string, string>
}

/** 演练一次的结果：不保存，只看按当前配置能取到什么。 */
export interface DryRunResult {
  level: ExternalLevel | string
  source: string
  message: string
  queried_at?: string | null
  data_as_of?: string | null
  facts?: Record<string, unknown>
}

/** 某个核验源已导入的一份快照。 */
export interface VerifierSnapshot {
  snapshot_date: string
  count: number
  created_at: string
}

export interface ExternalFact {
  id?: string
  project_id?: string
  bidder_id: string
  bidder_name?: string | null
  verifier_id: string
  verifier_name?: string | null
  level: ExternalLevel
  source: string
  queried_at: string
  data_as_of: string | null
  facts: Record<string, unknown>
  blocked_reason: string | null
  assistance_id: string | null
  job_id?: string | null
}

export type VerificationJobStatus = 'queued' | 'running' | 'succeeded' | 'failed'

export interface VerificationJob {
  id?: string
  status: VerificationJobStatus
  total: number
  done: number
  dry_run: boolean
  results: ExternalFact[]
  error: string | null
}

export type VerificationStatus = 'pending' | 'verified' | 'unable'

export interface Verification {
  id: string
  project_id: string
  subject: string
  item: string
  official_source: string | null
  status: VerificationStatus
  verifier: string | null
  verified_at: string | null
  evidence_name: string | null
  conclusion: string | null
  created_at: string
  reason_code?: string | null
  assistance_id?: string | null
}

export interface VerificationCreate {
  subject: string
  item: string
  official_source: string | null
}

export type CredentialStatus = 'active' | 'expired' | 'revoked'

export interface Credential {
  id: string
  verifier_id: string
  verifier_name?: string
  label: string
  kind?: string
  username?: string | null
  /** 只有掩码，原文永不返回 */
  masked: string
  expires_at: string | null
  revoked_at: string | null
  created_at: string
  /** 后端给了就按后端的；没给由客户端按有效期与吊销时间推出 */
  status?: CredentialStatus
}

export interface RefreshPlan {
  id: string
  verifier_id: string
  verifier_name?: string
  project_id: string | null
  project_name?: string | null
  interval_days: number
  enabled: boolean
  last_run_at: string | null
  next_run_at: string | null
}

export type RefreshRunStatus = 'running' | 'succeeded' | 'failed'

export interface RefreshRun {
  id: string
  plan_id: string
  status: RefreshRunStatus
  started_at: string
  finished_at: string | null
  stats: Record<string, unknown>
  error: string | null
}

/** 放宽联网限制的申请：等第二人确认后才生效。 */
export interface PendingApproval {
  id: string
  mode?: NetworkMode
  requested_by?: string | null
  requested_at?: string | null
  note?: string | null
}

export interface NetworkPolicy {
  mode: NetworkMode
  /** 后端给的中文名，如“受限（白名单）” */
  mode_name?: string | null
  scope: 'global' | 'project'
  project_id?: string | null
  /** 项目没有单独设置过、跟随全局时为 true */
  inherited?: boolean
  updated_at: string | null
  updated_by: string | null
  /** 放宽联网限制的申请正在等第二人确认 */
  pending_approval: PendingApproval | null
  /** 同一个字段后端可能给单条也可能给多条；客户端统一成数组 */
  pending_approvals?: PendingApproval[]
}

export type AssistanceStatus = 'open' | 'resolved' | 'dismissed'

export interface AssistanceRequest {
  id: string
  project_id: string
  project_name?: string
  kind: 'blocked' | 'assistance'
  reason_code: string
  reason_label?: string
  title: string
  /** 影响：契约里是一句说明；后端模型里是卡住的检查项数量。客户端统一成文字，数量另存 */
  impact: string
  impact_count?: number
  status: AssistanceStatus
  assignee: string | null
  created_at: string
  detail?: string
  what_is_needed?: string
  alternatives?: string[]
  blocked_item?: string
  verifier_id?: string | null
  verifier_name?: string | null
  subjects?: string[]
  resolution?: string
  resolved_at?: string | null
}

/** 一键处理时选的做法：改用快照或转人工核验，交给后端重试。 */
export type AssistanceAction = 'snapshot' | 'manual'

export type NotificationChannelKind = 'in_app' | 'webhook' | 'email' | 'bot'

export interface NotificationChannel {
  id: string
  kind: NotificationChannelKind
  /** 后端给的中文名 */
  kind_name?: string
  name: string
  enabled: boolean
  /** 配置里的敏感部分只有掩码 */
  masked: string | null
  /** 脱敏后的完整配置：明文键原样，密钥键为掩码 */
  config?: Record<string, string>
  /** 站内通知不可关闭 */
  closable?: boolean
}

export interface Notification {
  id: string
  event: string
  title: string
  body: string
  link: string | null
  created_at: string
  read_at: string | null
}

/* ───────── 以下为过渡期沿用的旧接口类型（/api/providers），第二批删除 ───────── */

export type ProviderMode = 'off' | 'snapshot' | 'mock' | 'manual'

export interface Provider {
  name: string
  /** 界面上显示的中文名称 */
  label: string
  kind: string
  kind_label: string
  mode: ProviderMode
  enabled: boolean
  rate_limit_rpm: number
  cache_ttl_s: number
  description: string
  /** 取不到数据时的降级去向；空串表示不降级 */
  fallback: string
  last_error: string | null
  snapshot_count: number
}

export interface ProviderUpdate {
  mode: ProviderMode
  enabled: boolean
  rate_limit_rpm: number
  cache_ttl_s: number
  fallback: string
}

/** 按数据源当前配置取到的一条外部事实。payload 里可能带 error（取不到时的原因）。 */
export interface ProviderFact {
  subject: string
  provider: string
  mode: string
  kind: string
  payload: Record<string, unknown>
  source_url: string | null
  queried_at: string
  snapshot_date: string | null
  raw_hash: string
  label: string
}

export interface ProviderSnapshot {
  snapshot_date: string
  count: number
  created_at: string
}
