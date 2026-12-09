/** 外部数据的接口客户端：核验源、一键核验、凭据、刷新计划、联网策略、问题看板、通知。归数据组（前端）维护。 */
import { ApiError, api } from '@/lib/api'
import { formRequest, query } from '@/lib/api/http'
import type {
  AssistanceAction,
  AssistanceRequest,
  AssistanceStatus,
  Credential,
  CredentialStatus,
  DryRunResult,
  ExternalFact,
  ExternalLevel,
  NetworkMode,
  NetworkPolicy,
  Notification,
  NotificationChannel,
  Page,
  PendingApproval,
  Provider,
  ProviderFact,
  ProviderSnapshot,
  ProviderUpdate,
  RefreshPlan,
  RefreshRun,
  Verification,
  VerificationCreate,
  VerificationJob,
  Verifier,
  VerifierMode,
  VerifierSnapshot,
  VerifierUpdate,
} from '@/lib/types'

/* ───────── 容错：后端字段可能多给、少给或换名字，客户端统一成界面要的形状 ───────── */

/** 接口还没交付（404、405、501）：页面显示“功能建设中”，不报错、不白屏。 */
export function notDelivered(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 405 || error.status === 501)
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

function text(value: unknown, fallback = ''): string {
  if (typeof value === 'string') return value
  if (value === null || value === undefined) return fallback
  return String(value)
}

function flag(value: unknown, fallback = false): boolean {
  return typeof value === 'boolean' ? value : fallback
}

function count(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.map((item) => text(item)).filter(Boolean) : []
}

function stringMap(value: unknown): Record<string, string> {
  const out: Record<string, string> = {}
  for (const [key, item] of Object.entries(record(value))) out[key] = text(item)
  return out
}

/** 列表接口可能直接给数组，也可能给 {items, total}；两种都收。 */
function rows(raw: unknown): unknown[] {
  if (Array.isArray(raw)) return raw
  const items = record(raw).items
  return Array.isArray(items) ? items : []
}

function toPage<T>(raw: unknown, map: (row: unknown) => T): Page<T> {
  const items = rows(raw).map(map)
  const total = count(record(raw).total)
  return { items, total: total ?? items.length }
}

const MODES: VerifierMode[] = ['off', 'live', 'snapshot', 'demo', 'manual']
const LEVELS: ExternalLevel[] = ['live', 'cache', 'snapshot', 'manual', 'unverified']
const NET_MODES: NetworkMode[] = ['offline', 'restricted', 'online']

function toMode(value: unknown): VerifierMode {
  const mode = text(value) as VerifierMode
  return MODES.includes(mode) ? mode : 'off'
}

function toLevel(value: unknown): ExternalLevel {
  const level = text(value) as ExternalLevel
  return LEVELS.includes(level) ? level : 'unverified'
}

function toNetworkMode(value: unknown): NetworkMode {
  const mode = text(value) as NetworkMode
  return NET_MODES.includes(mode) ? mode : 'restricted'
}

function toVerifier(raw: unknown): Verifier {
  const row = record(raw)
  const id = text(row.id) || text(row.code)
  return {
    id,
    code: text(row.code) || id,
    name: text(row.name, id),
    kind: text(row.kind),
    kind_label: text(row.kind_label),
    description: text(row.description) || undefined,
    access: text(row.access) || undefined,
    official_url: text(row.official_url),
    enabled: flag(row.enabled, true),
    mode: toMode(row.mode),
    fields: strings(row.fields),
    blocked_reasons: strings(row.blocked_reasons),
    default_blocked_reason: text(row.default_blocked_reason) || null,
    refresh_interval_days: count(row.refresh_interval_days),
    data_as_of: text(row.data_as_of) || null,
    has_credential: flag(row.has_credential),
    has_official_api: flag(row.has_official_api, text(row.access) === 'api'),
    column_map: stringMap(row.column_map ?? row.mapping),
    cache_ttl_hours: count(row.cache_ttl_hours),
    domain: text(row.domain) || null,
    base_url: text(row.base_url) || null,
    updated_at: text(row.updated_at) || null,
    updated_by: text(row.updated_by) || null,
  }
}

function toFact(raw: unknown): ExternalFact {
  const row = record(raw)
  return {
    id: text(row.id) || undefined,
    project_id: text(row.project_id) || undefined,
    bidder_id: text(row.bidder_id),
    bidder_name: text(row.bidder_name) || null,
    verifier_id: text(row.verifier_id),
    verifier_name: text(row.verifier_name) || null,
    level: toLevel(row.level),
    source: text(row.source),
    queried_at: text(row.queried_at),
    data_as_of: text(row.data_as_of) || null,
    facts: record(row.facts),
    blocked_reason: text(row.blocked_reason) || null,
    assistance_id: text(row.assistance_id) || null,
    job_id: text(row.job_id) || null,
  }
}

function toJob(raw: unknown): VerificationJob {
  const row = record(raw)
  return {
    id: text(row.id) || undefined,
    status: (['queued', 'running', 'succeeded', 'failed'].includes(text(row.status)) ? text(row.status) : 'queued') as VerificationJob['status'],
    total: count(row.total) ?? 0,
    done: count(row.done) ?? 0,
    dry_run: flag(row.dry_run),
    results: rows(row.results).map(toFact),
    error: text(row.error) || null,
  }
}

function toVerification(raw: unknown): Verification {
  const row = record(raw)
  return {
    id: text(row.id),
    project_id: text(row.project_id),
    subject: text(row.subject),
    item: text(row.item),
    official_source: text(row.official_source) || null,
    status: (['pending', 'verified', 'unable'].includes(text(row.status)) ? text(row.status) : 'pending') as Verification['status'],
    verifier: text(row.verifier) || null,
    verified_at: text(row.verified_at) || null,
    evidence_name: text(row.evidence_name) || null,
    conclusion: text(row.conclusion) || null,
    created_at: text(row.created_at),
    reason_code: text(row.reason_code) || null,
    assistance_id: text(row.assistance_id) || null,
  }
}

function toCredential(raw: unknown): Credential {
  const row = record(raw)
  const expiresAt = text(row.expires_at) || null
  const revokedAt = text(row.revoked_at) || null
  const given = text(row.status)
  let status: CredentialStatus = 'active'
  if (given === 'revoked' || given === 'expired' || given === 'active') status = given
  else if (revokedAt) status = 'revoked'
  else if (expiresAt && new Date(expiresAt).getTime() < Date.now()) status = 'expired'
  return {
    id: text(row.id),
    verifier_id: text(row.verifier_id),
    verifier_name: text(row.verifier_name) || undefined,
    label: text(row.label),
    kind: text(row.kind) || 'api_key',
    username: text(row.username) || null,
    masked: text(row.masked),
    expires_at: expiresAt,
    revoked_at: revokedAt,
    created_at: text(row.created_at),
    status,
  }
}

function toPlan(raw: unknown): RefreshPlan {
  const row = record(raw)
  return {
    id: text(row.id),
    verifier_id: text(row.verifier_id),
    verifier_name: text(row.verifier_name) || undefined,
    project_id: text(row.project_id) || null,
    project_name: text(row.project_name) || null,
    interval_days: count(row.interval_days) ?? 0,
    enabled: flag(row.enabled, true),
    last_run_at: text(row.last_run_at) || null,
    next_run_at: text(row.next_run_at) || null,
  }
}

function toRun(raw: unknown): RefreshRun {
  const row = record(raw)
  return {
    id: text(row.id),
    plan_id: text(row.plan_id),
    status: (['running', 'succeeded', 'failed'].includes(text(row.status)) ? text(row.status) : 'running') as RefreshRun['status'],
    started_at: text(row.started_at),
    finished_at: text(row.finished_at) || null,
    stats: record(row.stats),
    error: text(row.error) || null,
  }
}

function toApproval(raw: unknown): PendingApproval {
  const row = record(raw)
  const mode = text(row.mode) || text(row.target_mode) || text(row.requested_mode)
  return {
    id: text(row.id),
    mode: mode ? toNetworkMode(mode) : undefined,
    requested_by: text(row.requested_by) || text(row.created_by) || null,
    requested_at: text(row.requested_at) || text(row.created_at) || null,
    note: text(row.note) || null,
  }
}

function toPolicy(raw: unknown, scope: 'global' | 'project', projectId: string | null = null): NetworkPolicy {
  const row = record(raw)
  const single = row.pending_approval ? toApproval(row.pending_approval) : null
  const many = Array.isArray(row.pending_approvals) ? row.pending_approvals.map(toApproval) : []
  const pending = many.length ? many : single ? [single] : []
  return {
    mode: toNetworkMode(row.mode),
    mode_name: text(row.mode_name) || null,
    scope: text(row.scope) === 'project' ? 'project' : scope,
    project_id: text(row.project_id) || projectId,
    inherited: row.inherited === true,
    updated_at: text(row.updated_at) || null,
    updated_by: text(row.updated_by) || null,
    pending_approval: pending[0] ?? null,
    pending_approvals: pending,
  }
}

/** 影响：后端给数字（卡住多少个检查项）就说成一句话，给文字就原样用。 */
function toAssistance(raw: unknown): AssistanceRequest {
  const row = record(raw)
  const impact = row.impact
  const impactCount = typeof impact === 'number' ? impact : count(row.impact_count)
  return {
    id: text(row.id),
    project_id: text(row.project_id),
    project_name: text(row.project_name) || undefined,
    kind: text(row.kind) === 'assistance' ? 'assistance' : 'blocked',
    reason_code: text(row.reason_code),
    reason_label: text(row.reason_label) || undefined,
    title: text(row.title),
    impact: typeof impact === 'number' ? `卡住 ${impact} 项` : text(impact),
    impact_count: impactCount ?? undefined,
    status: (['open', 'resolved', 'dismissed'].includes(text(row.status)) ? text(row.status) : 'open') as AssistanceStatus,
    assignee: text(row.assignee) || null,
    created_at: text(row.created_at),
    detail: text(row.detail) || undefined,
    what_is_needed: text(row.what_is_needed) || undefined,
    alternatives: strings(row.alternatives),
    blocked_item: text(row.blocked_item) || undefined,
    verifier_id: text(row.verifier_id) || null,
    verifier_name: text(row.verifier_name) || null,
    subjects: strings(row.subjects),
    resolution: text(row.resolution) || undefined,
    resolved_at: text(row.resolved_at) || null,
  }
}

function toNotification(raw: unknown): Notification {
  const row = record(raw)
  return {
    id: text(row.id),
    event: text(row.event),
    title: text(row.title),
    body: text(row.body),
    link: text(row.link) || null,
    created_at: text(row.created_at),
    read_at: text(row.read_at) || null,
  }
}

function toDryRun(raw: unknown): DryRunResult {
  const row = record(raw)
  return {
    level: toLevel(row.level ?? row.mode),
    source: text(row.source),
    message: text(row.message ?? row.notice),
    queried_at: text(row.queried_at) || null,
    data_as_of: text(row.data_as_of) || text(row.snapshot_date) || null,
    facts: record(row.facts ?? row.payload),
  }
}

function toSnapshot(raw: unknown): VerifierSnapshot {
  const row = record(raw)
  return { snapshot_date: text(row.snapshot_date), count: count(row.count) ?? 0, created_at: text(row.created_at) }
}

/* ───────── 核验源 ───────── */

export const verifiersApi = {
  list: async (): Promise<Verifier[]> => rows(await api<unknown>('/verifiers')).map(toVerifier),
  update: async (id: string, body: VerifierUpdate): Promise<Verifier> =>
    toVerifier(await api<unknown>(`/verifiers/${encodeURIComponent(id)}`, { method: 'PUT', json: body })),
  /** 演练一次，不保存结果。先按契约路径找，找不到再试新路径，最后退回过渡期的查询接口。 */
  async dryRun(id: string, subject: string): Promise<DryRunResult> {
    const escaped = encodeURIComponent(id)
    try {
      return toDryRun(await api<unknown>(`/providers/${escaped}/dry-run${query({ subject })}`))
    } catch (error) {
      if (!notDelivered(error)) throw error
    }
    try {
      return toDryRun(await api<unknown>(`/verifiers/${escaped}/dry-run${query({ subject })}`))
    } catch (error) {
      if (!notDelivered(error)) throw error
    }
    return toDryRun(await api<unknown>(`/providers/${escaped}/query`, { method: 'POST', json: { subject } }))
  },
  /** 已导入的快照。新接口没交付时退回过渡期接口，两边都没有才报“功能建设中”。 */
  async snapshots(id: string): Promise<VerifierSnapshot[]> {
    const escaped = encodeURIComponent(id)
    try {
      return rows(await api<unknown>(`/verifiers/${escaped}/snapshots`)).map(toSnapshot)
    } catch (error) {
      if (!notDelivered(error)) throw error
    }
    return rows(await api<unknown>(`/providers/${escaped}/snapshots`)).map(toSnapshot)
  },
  async importSnapshot(id: string, file: File, snapshotDate: string): Promise<VerifierSnapshot> {
    const escaped = encodeURIComponent(id)
    const form = new FormData()
    form.append('file', file, file.name)
    form.append('snapshot_date', snapshotDate)
    try {
      return toSnapshot(await formRequest<unknown>(`/verifiers/${escaped}/snapshots`, 'POST', form))
    } catch (error) {
      if (!notDelivered(error)) throw error
    }
    return toSnapshot(await formRequest<unknown>(`/providers/${escaped}/snapshots`, 'POST', form))
  },
}

/* ───────── 一键核验与人工核验任务 ───────── */

export const verificationApi = {
  /** 一键核验：对选中的投标人与核验源执行降级链 */
  start: (body: { project_id: string; bidder_ids?: string[]; verifier_ids?: string[]; dry_run?: boolean }) =>
    api<{ job_id: string }>('/verifications', { method: 'POST', json: body }),
  job: async (jobId: string): Promise<VerificationJob> => toJob(await api<unknown>(`/jobs/${encodeURIComponent(jobId)}`)),
  facts: async (projectId: string): Promise<ExternalFact[]> =>
    rows(await api<unknown>(`/projects/${projectId}/external/facts`)).map(toFact),
  tasks: async (projectId: string): Promise<Page<Verification>> =>
    toPage(await api<unknown>(`/projects/${projectId}/verifications`), toVerification),
  createTask: async (projectId: string, body: VerificationCreate): Promise<Verification> =>
    toVerification(await api<unknown>(`/projects/${projectId}/verifications`, { method: 'POST', json: body })),
  /** 提交核验结论与存证 */
  completeTask: async (
    id: string,
    body: { status: Verification['status']; conclusion: string; verifier: string; evidence?: File | null },
  ): Promise<Verification> => {
    const form = new FormData()
    form.append('status', body.status)
    form.append('conclusion', body.conclusion)
    form.append('verifier', body.verifier)
    if (body.evidence) form.append('evidence', body.evidence, body.evidence.name)
    return toVerification(await formRequest<unknown>(`/verifications/${id}`, 'PUT', form))
  },
  evidenceUrl: (taskId: string) => `/api/verifications/${taskId}/evidence`,
  removeTask: (id: string) => api<void>(`/verifications/${id}`, { method: 'DELETE' }),
}

/* ───────── 凭据 ───────── */

export const credentialsApi = {
  list: async (): Promise<Credential[]> => rows(await api<unknown>('/credentials')).map(toCredential),
  /** secret 只提交不回显 */
  create: async (body: {
    verifier_id: string
    label: string
    kind?: string
    username?: string
    secret: string
    expires_at?: string
  }): Promise<Credential> =>
    toCredential(await api<unknown>('/credentials', { method: 'POST', json: body })),
  revoke: (id: string) => api<void>(`/credentials/${id}`, { method: 'DELETE' }),
}

/* ───────── 刷新计划与执行历史 ───────── */

export const refreshApi = {
  plans: async (): Promise<RefreshPlan[]> => rows(await api<unknown>('/refresh-plans')).map(toPlan),
  create: async (body: { verifier_id: string; project_id?: string; interval_days: number; enabled: boolean }): Promise<RefreshPlan> =>
    toPlan(await api<unknown>('/refresh-plans', { method: 'POST', json: body })),
  update: async (id: string, body: { interval_days?: number; enabled?: boolean }): Promise<RefreshPlan> =>
    toPlan(await api<unknown>(`/refresh-plans/${id}`, { method: 'PUT', json: body })),
  runNow: async (id: string): Promise<RefreshRun> => toRun(await api<unknown>(`/refresh-plans/${id}/run`, { method: 'POST' })),
  runs: async (params: { plan_id?: string; page?: number } = {}): Promise<Page<RefreshRun>> =>
    toPage(await api<unknown>(`/refresh-runs${query({ ...params, page_size: 20 })}`), toRun),
}

/* ───────── 联网策略 ───────── */

export const networkApi = {
  get: async (): Promise<NetworkPolicy> => toPolicy(await api<unknown>('/network/policy'), 'global'),
  /** 放宽联网限制需要第二人确认 */
  update: async (body: { mode: NetworkMode; note?: string }): Promise<NetworkPolicy> =>
    toPolicy(await api<unknown>('/network/policy', { method: 'PUT', json: body }), 'global'),
  getProject: async (projectId: string): Promise<NetworkPolicy> =>
    toPolicy(await api<unknown>(`/projects/${projectId}/network-policy`), 'project', projectId),
  updateProject: async (projectId: string, body: { mode: NetworkMode }): Promise<NetworkPolicy> =>
    toPolicy(await api<unknown>(`/projects/${projectId}/network-policy`, { method: 'PUT', json: body }), 'project', projectId),
}

/* ───────── 问题看板 ───────── */

export const assistanceApi = {
  list: async (params: { status?: AssistanceStatus; project_id?: string; sort?: 'impact' | 'time' } = {}): Promise<Page<AssistanceRequest>> =>
    toPage(await api<unknown>(`/assistance-requests${query({ ...params, page_size: 100 })}`), toAssistance),
  provide: async (id: string, body: { credential_id?: string; note?: string }): Promise<AssistanceRequest> =>
    toAssistance(await api<unknown>(`/assistance-requests/${id}/provide`, { method: 'POST', json: body })),
  /** 标记已解决并自动重试。action 说明这次是改用快照还是转人工核验，后端不认识这个字段时忽略即可。 */
  resolve: async (id: string, body: { action?: AssistanceAction; note?: string } = {}): Promise<AssistanceRequest> =>
    toAssistance(await api<unknown>(`/assistance-requests/${id}/resolve`, { method: 'POST', json: body })),
  dismiss: async (id: string, note: string): Promise<AssistanceRequest> =>
    toAssistance(await api<unknown>(`/assistance-requests/${id}/dismiss`, { method: 'POST', json: { note } })),
}

/* ───────── 通知 ───────── */

export const notificationsApi = {
  list: async (unreadOnly = false, page = 1): Promise<Page<Notification>> =>
    toPage(await api<unknown>(`/notifications${query({ unread_only: unreadOnly ? 1 : undefined, page, page_size: 20 })}`), toNotification),
  markRead: (body: { ids: string[] } | { all: boolean }) => api<void>('/notifications/read', { method: 'POST', json: body }),
  channels: async (): Promise<NotificationChannel[]> =>
    rows(await api<unknown>('/notifications/channels')).map((raw) => {
      const row = record(raw)
      const config = record(row.config)
      const masked = Object.entries(config)
        .filter(([key]) => /url|password|secret|token|key/i.test(key))
        .map(([, value]) => String(value))
        .join(' · ')
      return {
        id: text(row.id),
        kind: text(row.kind) as NotificationChannel['kind'],
        kind_name: text(row.kind_name) || undefined,
        name: text(row.name),
        enabled: row.enabled !== false,
        masked: masked || null,
        config: Object.fromEntries(Object.entries(config).map(([key, value]) => [key, String(value)])),
        closable: row.closable !== false,
      }
    }),
  updateChannel: (id: string, body: { enabled: boolean; config?: Record<string, string> }) =>
    api<NotificationChannel>(`/notifications/channels/${id}`, { method: 'PUT', json: body }),
  testChannel: (id: string) => api<{ ok: boolean; message: string }>('/notifications/test', { method: 'POST', json: { channel_id: id } }),
}

/* ───────── 过渡期沿用的旧客户端（/api/providers），第二批删除 ───────── */

/** 数据源名字可能带空格或斜杠，路径里必须转义。 */
function namePath(name: string): string {
  return encodeURIComponent(name)
}

export interface VerificationUpdate {
  status: Verification['status']
  conclusion: string
  verifier: string
  /** 存证文件可选：不传就沿用原来的存证。 */
  evidence?: File | null
}

export const providersApi = {
  list: () => api<Provider[]>('/providers'),
  update: (name: string, body: ProviderUpdate) =>
    api<Provider>(`/providers/${namePath(name)}`, { method: 'PUT', json: body }),
  snapshots: (name: string) => api<ProviderSnapshot[]>(`/providers/${namePath(name)}/snapshots`),
  importSnapshot: (name: string, file: File, snapshotDate: string) => {
    const form = new FormData()
    form.append('file', file, file.name)
    form.append('snapshot_date', snapshotDate)
    return formRequest<ProviderSnapshot>(`/providers/${namePath(name)}/snapshots`, 'POST', form)
  },
  /** 按数据源当前配置取一条外部事实；不联网。 */
  query: (name: string, subject: string) =>
    api<ProviderFact>(`/providers/${namePath(name)}/query`, { method: 'POST', json: { subject } }),
  /** 存证文件地址。图片与 PDF 直接在浏览器里打开，其余格式下载。 */
  evidenceUrl: (taskId: string) => `/api/verifications/${taskId}/evidence`,
  removeVerification: (id: string) => api<void>(`/verifications/${id}`, { method: 'DELETE' }),
  verifications: (projectId: string) => api<Page<Verification>>(`/projects/${projectId}/verifications`),
  createVerification: (projectId: string, body: VerificationCreate) =>
    api<Verification>(`/projects/${projectId}/verifications`, { method: 'POST', json: body }),
  updateVerification: (id: string, input: VerificationUpdate) => {
    const form = new FormData()
    form.append('status', input.status)
    form.append('conclusion', input.conclusion)
    form.append('verifier', input.verifier)
    if (input.evidence) form.append('evidence', input.evidence, input.evidence.name)
    return formRequest<Verification>(`/verifications/${id}`, 'PUT', form)
  },
}
