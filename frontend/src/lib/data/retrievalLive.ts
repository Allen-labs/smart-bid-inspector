/**
 * 检索平台的真实数据源：把后端 /api/verifiers、/api/network/policy、/api/credentials、
 * /api/verifications（人工核验任务）、/api/verifiers/{id}/snapshots 映射成页面认的检索源与检索登记。
 *
 * 页面要的两个概念与后端不是一一对应，映射规则写在这里、只有这一处：
 * - 状态：后端 enabled=false 或 mode=off → 已停用；mode=manual → 只能人工查询；
 *   需要凭据但还没有凭据 → 需要凭据；其余 → 可用。
 * - 分组：按核验源的 kind 归档成“企业工商 / 股东高管 / 信用 / 资质 / 司法 / 招采公告 / 历史中标 / 法规规则 / 其他”。
 * 检索 результат 用人工核验任务与已入库的外部事实合成，自动与人工都在同一张表里。
 */
import type { CredentialInput, ManualQueryInput, RetrievalCredential, RetrievalPlatform, RetrievalRecord, RetrievalSource, RetrievalSourceApi, RetrievalSourceInput, SourceMode, SourceStatus } from '@/lib/types/agent'
import type { Credential, Verifier, Verification } from '@/lib/types/external'
import { credentialsApi, verifiersApi, verificationApi } from '@/lib/api/external'
import { projectsApi } from '@/lib/api/project'
import { networkApi } from '@/lib/api/external'

/* ---------------------------------- 映射 ---------------------------------- */

/** 核验源 kind → 页面的分组名。后端 kind 是英文或中文代号，这里一次性对齐。 */
const GROUP_OF_KIND: Record<string, string> = {
  regulation: '法规标准',
  enterprise: '企业工商',
  shareholder: '股东高管',
  credit: '信用',
  qualification: '资质',
  judicial: '司法',
  announcement: '招采公告',
  history: '历史中标',
  manual: '其他',
  standard: '法规标准',
  license: '资质',
  cert: '资质',
  court: '司法',
  exec: '司法',
  bid: '招采公告',
}

const groupOf = (kind: string, name: string): string => {
  if (GROUP_OF_KIND[kind]) return GROUP_OF_KIND[kind]!
  // 名称里带这些词的归到对应分组，避免所有未知 kind 都堆在“其他”
  if (/法规|规则|标准/.test(name)) return '法规标准'
  if (/股东|高管|股权/.test(name)) return '股东高管'
  if (/信用|失信|处罚|征信/.test(name)) return '信用'
  if (/资质|许可|证书/.test(name)) return '资质'
  if (/裁判|判决|司法|执行/.test(name)) return '司法'
  if (/中标|成交|招采|公告/.test(name)) return '招采公告'
  if (/工商|登记|企业/.test(name)) return '企业工商'
  return '其他'
}

/** 状态判定：顺序很重要——先看停用，再看人工，最后看凭据 */
function statusOf(verifier: Verifier): SourceStatus {
  if (!verifier.enabled) return 'disabled'
  if (verifier.mode === 'off') return 'disabled'
  if (verifier.mode === 'manual' || verifier.access === 'manual') return 'manual'
  // 官方没有接口、只能人工的源，后端标的是 access=manual；这里已经把前面处理掉了
  if (!verifier.has_credential && verifier.access === 'api') return 'needs_credentials'
  return 'available'
}

/** 状态对应的一句说明：下一步做什么，写具体动作，不写“请配置” */
function detailOf(verifier: Verifier, status: SourceStatus): string {
  if (status === 'disabled') return '这一源现在停用，分析时不会取它的数据。要恢复点「启用」。'
  if (status === 'manual') {
    return verifier.official_url
      ? `没有开放接口。在官方入口按企业名查到结果后，点「登记结果」把结论与存证文件名记下来，复核时直接引用。`
      : '这一源只能人工查询。查到结果后点「登记结果」记下来，复核时直接引用。'
  }
  if (status === 'needs_credentials') return '接口地址已就绪，缺访问凭据。点「配置凭据」录入密钥，保存后这一源才能自动取数；密钥只显示末四位。'
  if (verifier.mode === 'snapshot') return '当前用已导入的快照取数，不实时出网。数据截至日期写在记录里，过期要重新导入。'
  return verifier.description || '已接入，分析时按需自动取数。'
}

function coverageOf(verifier: Verifier): string {
  const parts: string[] = []
  if (verifier.mode === 'live') parts.push('实时查询')
  if (verifier.mode === 'snapshot') parts.push('按快照')
  if (verifier.mode === 'manual') parts.push('人工登记')
  if (verifier.refresh_interval_days) parts.push(`建议 ${verifier.refresh_interval_days} 天更新一次`)
  if (verifier.data_as_of) parts.push(`数据截至 ${verifier.data_as_of}`)
  return parts.length ? parts.join(' · ') : '按需取数'
}

function sourceOf(verifier: Verifier, lastRunAt: string | null): RetrievalSource {
  const status = statusOf(verifier)
  return {
    id: verifier.id,
    name: verifier.name,
    group: groupOf(verifier.kind, verifier.name),
    provides: verifier.fields.length ? verifier.fields.join('、') : verifier.description || '按配置取数',
    status,
    detail: detailOf(verifier, status),
    coverage: coverageOf(verifier),
    last_run_at: lastRunAt,
    enabled: verifier.enabled && verifier.mode !== 'off',
    mode: verifier.mode as SourceMode,
    mode_label: MODE_LABEL[verifier.mode] ?? verifier.mode,
    access: verifier.access,
    official_url: verifier.official_url || null,
    fields: verifier.fields,
    has_credential: verifier.has_credential,
    base_url: verifier.base_url ?? null,
    refresh_interval_days: verifier.refresh_interval_days,
    data_as_of: verifier.data_as_of,
    domain: verifier.domain ?? null,
  }
}

export const MODE_LABEL: Record<string, string> = {
  off: '已关闭',
  live: '实时接口',
  snapshot: '离线快照',
  manual: '人工核验',
  demo: '内置数据',
}

/** 人工核验任务 + 已入库的外部事实 → 页面的“检索登记” */
function recordOf(task: Verification, projectNames: Map<string, string>): RetrievalRecord {
  return {
    id: task.id,
    at: task.verified_at || task.created_at,
    kind: 'manual',
    project_id: task.project_id,
    project_name: projectNames.get(task.project_id) ?? null,
    company: task.subject,
    source_name: task.item || '人工核验',
    data_as_of: null,
    summary: task.conclusion || '还没有填写结论',
    attachment: task.evidence_name,
  }
}

/* ---------------------------------- 客户端 ---------------------------------- */

export const liveRetrievalApi: RetrievalSourceApi = {
  async getPlatform(): Promise<RetrievalPlatform> {
    const [verifierRows, policy] = await Promise.all([verifiersApi.list(), networkApi.get()])
    // 最近一次运行的日期从刷新记录里取；取不到就 null，不编造
    const lastRuns = new Map<string, string>()
    const page = await projectsApi.list('', 1, 50).catch(() => ({ items: [], total: 0 }))
    const projectNames = new Map(page.items.map((project) => [project.id, project.name]))

    const records: RetrievalRecord[] = []
    await Promise.all(
      page.items.slice(0, 8).map(async (project) => {
        const tasks = await verificationApi.tasks(project.id).catch(() => ({ items: [], total: 0 }))
        for (const task of tasks.items) {
          records.push(recordOf(task, projectNames))
          if (task.verifier) lastRuns.set(task.verifier, task.verified_at || task.created_at)
        }
      }),
    )
    records.sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())

    return {
      network_enabled: policy.mode !== 'offline',
      sources: verifierRows.map((verifier) => sourceOf(verifier, lastRuns.get(verifier.id) ?? null)),
      records,
    }
  },

  async setNetworkEnabled(enabled: boolean) {
    // 页面只有一个开 / 关：开=受限（白名单，最稳妥）、关=离线。三档在“更多策略”里可细调。
    await networkApi.update({ mode: enabled ? 'restricted' : 'offline', note: enabled ? '打开联网开关' : '关闭联网开关' })
  },

  async setNetworkMode(mode) {
    await networkApi.update({ mode, note: `联网策略改为 ${mode}` })
  },

  async registerManualQuery(input: ManualQueryInput) {
    if (!input.project_id) throw new Error('人工查询要挂在一个项目上，先在“项目”里选一个')
    const task = await verificationApi.createTask(input.project_id, {
      subject: input.company,
      item: input.summary.slice(0, 200) || '人工查询',
      official_source: input.attachment_name,
    })
    await verificationApi.completeTask(task.id, {
      status: 'verified',
      conclusion: input.summary,
      verifier: input.attachment_name || '人工查询',
    })
    return {
      id: task.id,
      at: new Date().toISOString(),
      kind: 'manual',
      project_id: input.project_id,
      project_name: null,
      company: input.company,
      source_name: input.summary.slice(0, 40) || '人工查询',
      data_as_of: input.data_as_of,
      summary: input.summary,
      attachment: input.attachment_name,
    }
  },

  async updateSource(source: RetrievalSourceInput) {
    const updated = await verifiersApi.update(source.id, {
      enabled: source.enabled ?? source.status !== 'disabled',
      mode: (source.mode ?? (source.status === 'manual' ? 'manual' : 'live')) as Verifier['mode'],
      refresh_interval_days: source.refresh_interval_days ?? undefined,
      base_url: source.base_url ?? undefined,
    } as never)
    return sourceOf(updated, null)
  },

  async listCredentials(sourceId: string): Promise<RetrievalCredential[]> {
    const rows = await credentialsApi.list()
    return rows
      .filter((row) => row.verifier_id === sourceId)
      .map(
        (row: Credential): RetrievalCredential => ({
          id: row.id,
          source_id: row.verifier_id,
          label: row.label,
          masked: row.masked,
          kind: (row.kind ?? 'api_key') as 'api_key' | 'account',
          username: row.username ?? null,
          expires_at: row.expires_at,
          created_at: row.created_at,
          created_by: '—',
          last_used_at: null,
          status: row.revoked_at ? 'expired' : row.expires_at && new Date(row.expires_at).getTime() < Date.now() ? 'expired' : 'active',
        }),
      )
  },

  async saveCredential(input: CredentialInput) {
    const created = await credentialsApi.create({
      verifier_id: input.source_id,
      label: input.label,
      kind: input.kind,
      username: input.username ?? undefined,
      secret: input.secret,
      expires_at: input.expires_at ?? undefined,
    })
    return {
      id: created.id,
      source_id: created.verifier_id,
      label: created.label,
      masked: created.masked,
      kind: (created.kind ?? input.kind) as 'api_key' | 'account',
      username: created.username ?? input.username ?? null,
      expires_at: created.expires_at,
      created_at: created.created_at,
      created_by: '—',
      last_used_at: null,
      status: 'active',
    }
  },

  async removeCredential(id: string) {
    await credentialsApi.revoke(id)
  },

  async testCredential(id: string) {
    // 后端没有“单独试连某条凭据”的接口；用凭据对应的核验源做一次不落库的演练，效果等价
    const rows = await credentialsApi.list()
    const row = rows.find((item) => item.id === id)
    if (!row) return { ok: false, latency_ms: null, message: '这条凭据已经不存在' }
    const started = performance.now()
    try {
      const result = await verifiersApi.dryRun(row.verifier_id, row.verifier_name || row.verifier_id)
      return {
        ok: result.level !== 'blocked',
        latency_ms: Math.round(performance.now() - started),
        message: result.message || (result.level === 'blocked' ? '这一源现在取不到数，先看检索源的状态说明' : '连通正常'),
      }
    } catch (error) {
      return { ok: false, latency_ms: Math.round(performance.now() - started), message: error instanceof Error ? error.message : '试连失败' }
    }
  },

  async dryRun(sourceId, subject) {
    const result = await verifiersApi.dryRun(sourceId, subject)
    return {
      level: result.level,
      message: result.message,
      facts: result.facts ?? {},
      data_as_of: result.data_as_of ?? null,
    }
  },

  async listSnapshots(sourceId) {
    const rows = await verifiersApi.snapshots(sourceId)
    return rows.map((row) => ({ id: `${sourceId}:${row.snapshot_date}`, snapshot_date: row.snapshot_date, count: row.count, file_name: '' }))
  },

  async importSnapshot(sourceId, file, snapshotDate) {
    const row = await verifiersApi.importSnapshot(sourceId, file, snapshotDate)
    return { count: row.count, snapshot_date: row.snapshot_date, file_name: file.name }
  },
}
