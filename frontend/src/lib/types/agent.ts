/**
 * 智能体与检索平台的数据契约。
 * 智能体页回答：模型与规则怎么配合，智能体能做什么。
 * 检索平台回答：能接哪些数据，接上了没有，查到了什么。
 */
import type { CategoryKey, ModelOpinion, RiskGrade } from './analysis'

export type { CategoryKey, RiskGrade }

/* ---------------------------------- 智能体 ---------------------------------- */

export interface JudgementRecord {
  id: string
  at: string
  project_id: string
  project_name: string
  clue_title: string
  category: CategoryKey
  rule_grade: RiskGrade
  model_opinion: ModelOpinion | null
  final_grade: RiskGrade
  /** 模型给的理由 */
  reason: string
  /** 模型的结论与理由是否一致；不一致时不采用标签，记为待人工确认 */
  consistent: boolean
}

export interface JudgementStats {
  total: number
  supported: number
  overruled: number
  doubtful: number
  /** 结论与理由不一致、转人工确认的条数 */
  manual: number
}

export type CapabilityStatus = 'available' | 'partial' | 'unavailable'

/** 分析能力三层：离线规则加知识库、模型、检索平台 */
export interface CapabilityLayer {
  key: 'offline' | 'model' | 'retrieval'
  name: string
  description: string
  status: CapabilityStatus
  /** 现在的状态说明了什么、影响什么 */
  detail: string
}

/** 按分析任务配置的模型。界面上只出现这里给出的名称。 */
export interface ModelProfile {
  id: string
  task: string
  model_name: string
  enabled: boolean
  status: 'connected' | 'unverified' | 'failed'
  latency_ms: number | null
  checked_at: string | null
}

export interface ExternalAgent {
  id: string
  name: string
  description: string
  connected: boolean
}

export interface AgentWorkbench {
  stats: JudgementStats
  records: JudgementRecord[]
  layers: CapabilityLayer[]
  models: ModelProfile[]
  /** 智能体能查什么、不能改什么 */
  boundary: { can: string[]; cannot: string[] }
  external_agents: ExternalAgent[]
}

export interface ModelInput {
  model_name: string
  enabled: boolean
}

export interface AgentSource {
  getWorkbench(): Promise<AgentWorkbench>
  updateModel(id: string, input: ModelInput): Promise<ModelProfile>
  checkModel(id: string): Promise<ModelProfile>
  toggleExternalAgent(id: string, connected: boolean): Promise<void>
}

/* ---------------------------------- 检索平台 ---------------------------------- */

/** 检索源现在的状态：可用、需要凭据、只能人工查询、已停用 */
export type SourceStatus = 'available' | 'needs_credentials' | 'manual' | 'disabled'

/** 取数方式，与后端 config/verifiers.yaml 的 mode 一致 */
export type SourceMode = 'off' | 'live' | 'snapshot' | 'manual'

export interface RetrievalSource {
  id: string
  name: string
  /** 企业工商、股东高管、信用、资质、历史中标 */
  group: string
  /** 能查到什么 */
  provides: string
  status: SourceStatus
  /** 这个状态意味着什么、怎么办 */
  detail: string
  /** 覆盖范围 */
  coverage: string
  last_run_at: string | null
  /** 以下字段来自后端核验源注册表，真实配置存在这些字段里 */
  enabled?: boolean
  mode?: SourceMode
  mode_label?: string
  access?: string
  /** 官方查询入口：人工核验时点这里去查 */
  official_url?: string | null
  /** 这一源能取到哪些字段 */
  fields?: string[]
  has_credential?: boolean
  refresh_interval_days?: number | null
  data_as_of?: string | null
  /** 受限白名单模式下出网要匹配的域名 */
  domain?: string | null
  /** 实际调用的接口地址：配过就用配的，没配就是官方地址 */
  base_url?: string | null
}

export interface RetrievalRecord {
  id: string
  at: string
  kind: 'auto' | 'manual'
  project_id: string | null
  project_name: string | null
  company: string
  source_name: string
  /** 数据截至日期 */
  data_as_of: string | null
  summary: string
  /** 人工查询登记时附上的存证文件名 */
  attachment: string | null
}

export interface RetrievalPlatform {
  network_enabled: boolean
  sources: RetrievalSource[]
  records: RetrievalRecord[]
}

export interface ManualQueryInput {
  project_id: string | null
  company: string
  source_id: string
  data_as_of: string
  summary: string
  attachment_name: string | null
}

/** 一个检索源的凭据：只保存掩码，明文不进界面 */
export interface RetrievalCredential {
  id: string
  source_id: string
  /** 给这条凭据起的名，如“张工申请的接口密钥” */
  label: string
  /** API 密钥型只填密钥；账号型用户名明文保存，密码加密 */
  kind?: 'api_key' | 'account'
  username?: string | null
  /** 掩码后的密钥，例如 sk-****3f9a */
  masked: string
  /** 到期日；不限期为 null */
  expires_at: string | null
  created_at: string
  created_by: string
  /** 最近一次使用；从没用过为 null */
  last_used_at: string | null
  status: 'active' | 'expiring' | 'expired'
}

export interface CredentialInput {
  source_id: string
  label: string
  kind: NonNullable<RetrievalCredential['kind']>
  /** 账号型必填；API 密钥型留空 */
  username?: string | null
  /** 明文只在提交时出现，保存后界面只拿到 masked */
  secret: string
  expires_at: string | null
}

export interface RetrievalSourceInput {
  id: string
  name: string
  group: string
  provides: string
  status: SourceStatus
  detail: string
  coverage: string
  /** 启停与取数方式：后端核验源注册表里的真配置 */
  enabled?: boolean
  mode?: SourceMode
  refresh_interval_days?: number | null
  official_url?: string | null
  /** 接口地址：换代理或网关时填 */
  base_url?: string | null
}

export interface RetrievalSourceApi {
  getPlatform(): Promise<RetrievalPlatform>
  setNetworkEnabled(enabled: boolean): Promise<void>
  /** 联网策略的三档：离线、受限（白名单）、在线 */
  setNetworkMode?(mode: 'offline' | 'restricted' | 'online'): Promise<void>
  registerManualQuery(input: ManualQueryInput): Promise<RetrievalRecord>
  updateSource(source: RetrievalSourceInput): Promise<RetrievalSource>
  /** 某个检索源下已保存的凭据 */
  listCredentials(sourceId: string): Promise<RetrievalCredential[]>
  saveCredential(input: CredentialInput): Promise<RetrievalCredential>
  removeCredential(id: string): Promise<void>
  /** 用已保存的凭据试连一次，返回是否通、耗时 */
  testCredential(id: string): Promise<{ ok: boolean; latency_ms: number | null; message: string }>
  /** 按当前配置查询一次，不落外部事实：用来验证连通与字段映射 */
  dryRun?(sourceId: string, subject: string): Promise<{ level: string; message: string; facts: Record<string, unknown>; data_as_of: string | null }>
  /** 导入离线快照（JSON / CSV），导入后这一源可用快照模式取数 */
  importSnapshot?(sourceId: string, file: File, snapshotDate: string): Promise<{ count: number; snapshot_date: string; file_name: string }>
  /** 快照列表 */
  listSnapshots?(sourceId: string): Promise<Array<{ id: string; snapshot_date: string; count: number; file_name: string }>>
}

export type { ModelOpinion } from './analysis'
