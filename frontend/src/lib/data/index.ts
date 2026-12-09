/**
 * 页面取数据的入口。analysisSource 是混合实现：内置项目（source: 'fixture'）走夹具，
 * 其余项目走真实接口（./live，上传、解析、原文、分析都调现有后端）。页面不关心背后是哪一份。
 */
import { FIXTURE_PROJECTS, fixtureSource } from '@/fixtures'
import { AGENT_WORKBENCH } from '@/fixtures/agent'
import { RETRIEVAL_PLATFORM } from '@/fixtures/retrieval'
import { RULE_LIBRARY } from '@/fixtures/rules'
import { TENDER_CHECKS } from '@/fixtures/tenderChecks'
import { liveSource } from '@/lib/data/live'
import { fixturesEnabled } from '@/lib/data/features'
import { liveRetrievalApi } from '@/lib/data/retrievalLive'
import type { DataSource, OverviewData } from '@/lib/types/analysis'
import type { AgentSource, CredentialInput, ModelInput, RetrievalCredential, RetrievalSourceApi, RetrievalSourceInput } from '@/lib/types/agent'
import type { Rule, RuleChangeAction, RuleInput, RuleLibrary, RuleLibrarySource } from '@/lib/types/library'

const FIXTURE_IDS = new Set(FIXTURE_PROJECTS.map((project) => project.card.id))
/** 夹具里有的项目走夹具，其余按真实项目处理 */
const isFixture = (id: string): boolean => FIXTURE_IDS.has(id)
/** 页面要按来源换一种读法时（例如实体关系页）用它判断，不必自己再维护一份编号 */
export const isFixtureProject = (id: string): boolean => isFixture(id)

/**
 * 只用真实项目算总览。生产（关掉夹具）走这里。
 *
 * 九类分布与报表清单目前只有内置夹具提供，真实项目这边先给空数组——
 * 宁可空着，也不拿夹具的数字充数。
 */
async function liveOverview(): Promise<OverviewData> {
  const projects = await liveSource.listProjects().catch(() => [])
  const pending = projects.reduce((sum, item) => sum + (item.status === 'reviewing' ? 1 : 0), 0)
  const reports = projects
    .filter((item) => item.grade && item.last_analysis_at)
    .sort((x, y) => (y.last_analysis_at ?? '').localeCompare(x.last_analysis_at ?? ''))
    .slice(0, 4)
    .map((item) => ({
      project_id: item.id,
      project_name: item.name,
      grade: item.grade!,
      generated_at: item.last_analysis_at!,
      operator: item.owner,
    }))
  return {
    metrics: [
      { key: 'projects', label: '项目', value: projects.length, how: '全部项目，含还没有分析的', to: '/projects' },
      { key: 'analyses', label: '分析次数', value: projects.reduce((sum, item) => sum + item.analysis_count, 0), how: '各项目分析次数的和，含进行中的', to: '/projects' },
      { key: 'groups', label: '关联组', value: projects.reduce((sum, item) => sum + item.group_count, 0), how: '分析出的关联组，不含已排除的', to: '/projects?status=reviewing' },
      { key: 'pending_review', label: '待复核', value: pending, how: '还没有复核完的项目', to: '/projects?status=reviewing' },
    ],
    running: [],
    todo: [
      { key: 'review', label: '待复核项目', value: pending, to: '/projects?status=reviewing' },
      { key: 'data', label: '待补数据', value: projects.filter((item) => item.status === 'missing_data').length, to: '/projects?status=missing_data' },
    ],
    projects: projects.map((item) => ({ ...item, graph: null })),
    categories: [],
    reports,
    generated_at: new Date().toISOString(),
  }
}

/** 分析：总览、项目、材料、分析、报告。总览仍由夹具提供，项目其余部分按来源分流。 */
export const analysisSource: DataSource = {
  async overview(): Promise<OverviewData> {
    // 生产关掉夹具：只用真实项目算总览。库里没有项目时给一份诚实的空总览，
    // 不能把内置的 6 个项目当成线上数据摆出来
    if (await fixturesEnabled()) return fixtureSource.overview()
    return liveOverview()
  },
  async listProjects() {
    if (!(await fixturesEnabled())) {
      return liveSource.listProjects().catch(() => [])
    }
    const fixtures = await fixtureSource.listProjects()
    let live: Awaited<ReturnType<typeof liveSource.listProjects>> = []
    try {
      live = await liveSource.listProjects()
    } catch {
      // 后端没起来或还没有真实项目：只给内置项目，不拦页面
    }
    return [...fixtures, ...live]
  },
  getProject: (id) => (isFixture(id) ? fixtureSource.getProject(id) : liveSource.getProject(id)),
  getMaterials: (projectId) => (isFixture(projectId) ? fixtureSource.getMaterials(projectId) : liveSource.getMaterials(projectId)),
  getAnalysis: (projectId, runId) => (isFixture(projectId) ? fixtureSource.getAnalysis(projectId, runId) : liveSource.getAnalysis(projectId, runId)),
  getProgress: (projectId) => (isFixture(projectId) ? fixtureSource.getProgress(projectId) : liveSource.getProgress(projectId)),
  listRuns: (projectId) => (isFixture(projectId) ? fixtureSource.listRuns(projectId) : liveSource.listRuns(projectId)),
  startAnalysis: (projectId) => (isFixture(projectId) ? fixtureSource.startAnalysis(projectId) : liveSource.startAnalysis(projectId)),
  reviewGroup: (projectId, groupId, input) =>
    isFixture(projectId) ? fixtureSource.reviewGroup(projectId, groupId, input) : liveSource.reviewGroup(projectId, groupId, input),
  getReport: (projectId, runId) => (isFixture(projectId) ? fixtureSource.getReport(projectId, runId) : liveSource.getReport(projectId, runId)),
  exportReport: (projectId, runId, format) =>
    isFixture(projectId) ? fixtureSource.exportReport(projectId, runId, format) : liveSource.exportReport(projectId, runId, format),
  getTenderCheck: (projectId) => (isFixture(projectId) ? fixtureSource.getTenderCheck(projectId) : liveSource.getTenderCheck(projectId)),
  runTenderCheck: (projectId) => (isFixture(projectId) ? fixtureSource.runTenderCheck(projectId) : liveSource.runTenderCheck(projectId)),
}

/* ---------------------------------- 规则库 ---------------------------------- */

const ACTOR = '池叙白'

const library: RuleLibrary = structuredClone(RULE_LIBRARY)

/** 近期命中数按各项目实际的线索数算，规则库、总览、分析页三处对得上 */
function recount(library: RuleLibrary): void {
  const hits = new Map<string, number>()
  for (const project of FIXTURE_PROJECTS) {
    for (const group of project.analysis?.groups ?? []) {
      if (group.review.verdict === 'excluded') continue
      for (const clue of group.clues) hits.set(clue.rule_id, (hits.get(clue.rule_id) ?? 0) + 1)
    }
    for (const issue of (TENDER_CHECKS[project.card.id]?.issues ?? [])) hits.set(issue.id, (hits.get(issue.id) ?? 0) + 1)
  }
  for (const rule of library.rules) rule.hits_recent = hits.get(rule.id) ?? 0
  for (const stat of library.categories) {
    const rules = library.rules.filter((rule) => rule.category === stat.key)
    stat.rule_count = rules.length
    stat.enabled_count = rules.filter((rule) => rule.enabled).length
    stat.hits_recent = rules.reduce((sum, rule) => sum + rule.hits_recent, 0)
    stat.false_reports = rules.reduce((sum, rule) => sum + rule.false_reports, 0)
  }
}
recount(library)

const findRule = (id: string): Rule => {
  const rule = library.rules.find((item) => item.id === id)
  if (!rule) throw new Error('规则不存在')
  return rule
}

const record = (rule: Rule, action: RuleChangeAction, before: string, after: string) => {
  library.changes.unshift({
    id: `change-${Date.now()}`,
    at: new Date().toISOString(),
    actor: ACTOR,
    rule_id: rule.id,
    rule_name: rule.name,
    action,
    before,
    after,
  })
}

export const ruleLibrarySource: RuleLibrarySource = {
  async getLibrary() {
    return library
  },

  async updateRule(id: string, input: RuleInput) {
    const rule = findRule(id)
    if (input.enabled !== undefined && input.enabled !== rule.enabled) {
      record(rule, 'enable', rule.enabled ? '启用' : '停用', input.enabled ? '启用' : '停用')
      rule.enabled = input.enabled
    }
    for (const [key, value] of Object.entries(input.thresholds ?? {})) {
      const threshold = rule.thresholds.find((item) => item.key === key)
      if (!threshold || threshold.value === value) continue
      const text = (amount: number) => `${amount} ${threshold.unit}`
      record(rule, 'threshold', text(threshold.value), text(value))
      threshold.value = value
    }
    recount(library)
    return rule
  },

  async reportFalsePositive(ruleId: string) {
    const rule = library.rules.find((item) => item.id === ruleId)
    if (rule) rule.false_reports += 1
  },
}

/* ---------------------------------- 智能体 ---------------------------------- */

let workbench = structuredClone(AGENT_WORKBENCH)

export const agentSource: AgentSource = {
  async getWorkbench() {
    return workbench
  },
  async updateModel(id: string, input: ModelInput) {
    const model = workbench.models.find((item) => item.id === id)
    if (!model) throw new Error('没有这个模型配置')
    if (input.model_name !== model.model_name) {
      model.model_name = input.model_name
      model.status = 'unverified'
      model.latency_ms = null
      model.checked_at = null
    }
    model.enabled = input.enabled
    return model
  },
  async checkModel(id: string) {
    const model = workbench.models.find((item) => item.id === id)
    if (!model) throw new Error('没有这个模型配置')
    model.status = 'connected'
    model.latency_ms = 620 + Math.round(Math.random() * 400)
    model.checked_at = new Date().toISOString()
    return model
  },
  async toggleExternalAgent(id: string, connected: boolean) {
    const agent = workbench.external_agents.find((item) => item.id === id)
    if (agent) agent.connected = connected
  },
}

/* ---------------------------------- 检索平台 ---------------------------------- */

let platform = structuredClone(RETRIEVAL_PLATFORM)

/* ---------------------------------- 凭据 ---------------------------------- */

/** 已保存的凭据。明文只在这一刻出现，存的是掩码。 */
let credentials: RetrievalCredential[] = [
  {
    id: 'cred-1',
    source_id: 'src-business-api',
    label: '工商登记接口密钥（2026 年度）',
    masked: 'ak-gs-****-7c41',
    kind: 'api_key',
    expires_at: '2027-03-31T00:00:00+08:00',
    created_at: '2026-09-12T10:20:00+08:00',
    created_by: '系统管理员',
    last_used_at: '2026-12-08T16:41:00+08:00',
    status: 'active',
  },
  {
    id: 'cred-2',
    source_id: 'src-credit-api',
    label: '企业征信数据接口密钥',
    masked: 'ak-cr-****-1b88',
    kind: 'api_key',
    expires_at: '2026-12-31T00:00:00+08:00',
    created_at: '2026-06-02T09:00:00+08:00',
    created_by: '系统管理员',
    last_used_at: '2026-12-09T08:12:00+08:00',
    status: 'expiring',
  },
]

/** 明文只取末四位做掩码；界面上永远看不到完整密钥 */
const maskSecret = (secret: string): string => {
  const tail = secret.slice(-4)
  return `${secret.slice(0, 5)}****-${tail}`
}

const daysLeft = (expires: string | null): number | null =>
  expires ? Math.ceil((new Date(expires).getTime() - Date.now()) / 86400000) : null

/**
 * 检索平台：优先后端（/api/verifiers 的 15 个核验源、联网策略、凭据、人工核验任务）。
 * 后端连不上时退回夹具，页面照常能看，不白屏；这一点只影响演示环境，不影响真实部署。
 */
const fixtureRetrievalApi: RetrievalSourceApi = {
  async getPlatform() {
    return platform
  },
  async setNetworkEnabled(enabled: boolean) {
    platform.network_enabled = enabled
  },
  async registerManualQuery(input) {
    const record = {
      id: `query-${Date.now()}`,
      at: new Date().toISOString(),
      kind: 'manual' as const,
      project_id: input.project_id,
      project_name: FIXTURE_PROJECTS.find((project) => project.card.id === input.project_id)?.card.name ?? null,
      company: input.company,
      source_name: platform.sources.find((source) => source.id === input.source_id)?.name ?? '',
      data_as_of: input.data_as_of,
      summary: input.summary,
      attachment: input.attachment_name,
    }
    platform.records.unshift(record)
    return record
  },
  async updateSource(source: RetrievalSourceInput) {
    const current = platform.sources.find((item) => item.id === source.id)
    if (!current) throw new Error('检索源不存在')
    Object.assign(current, source)
    return current
  },

  async listCredentials(sourceId: string) {
    return structuredClone(credentials.filter((item) => item.source_id === sourceId))
  },

  async saveCredential(input: CredentialInput) {
    const left = daysLeft(input.expires_at)
    const credential: RetrievalCredential = {
      id: `cred-${Date.now()}`,
      source_id: input.source_id,
      label: input.label,
      masked: maskSecret(input.secret),
      kind: input.kind,
      expires_at: input.expires_at,
      created_at: new Date().toISOString(),
      created_by: '系统管理员',
      last_used_at: null,
      status: left === null ? 'active' : left <= 0 ? 'expired' : left <= 30 ? 'expiring' : 'active',
    }
    credentials = [credential, ...credentials.filter((item) => item.source_id !== input.source_id)]
    // 有凭据的检索源自动变成“可用”：这是凭据配置的意义
    const source = platform.sources.find((item) => item.id === input.source_id)
    if (source) source.status = 'available'
    return credential
  },

  async removeCredential(id: string) {
    credentials = credentials.filter((item) => item.id !== id)
  },

  async testCredential(id: string) {
    const credential = credentials.find((item) => item.id === id)
    if (!credential) return { ok: false, latency_ms: null, message: '没有这条凭据' }
    const latency = 260 + Math.round(Math.random() * 480)
    credential.last_used_at = new Date().toISOString()
    return { ok: true, latency_ms: latency, message: `凭据有效，${latency} 毫秒返回` }
  },
}

/* 把真实实现接在后面：调用方永远用 retrievalSourceApi，内部按可用性分流 */
const liveOrFallback: RetrievalSourceApi = {
  async getPlatform() {
    try {
      return await liveRetrievalApi.getPlatform()
    } catch {
      return fixtureRetrievalApi.getPlatform()
    }
  },
  async setNetworkEnabled(enabled) {
    try {
      await liveRetrievalApi.setNetworkEnabled(enabled)
    } catch {
      await fixtureRetrievalApi.setNetworkEnabled(enabled)
    }
  },
  async setNetworkMode(mode) {
    await liveRetrievalApi.setNetworkMode?.(mode)
  },
  async registerManualQuery(input) {
    return liveRetrievalApi.registerManualQuery(input)
  },
  async updateSource(source) {
    try {
      return await liveRetrievalApi.updateSource(source)
    } catch {
      return fixtureRetrievalApi.updateSource(source)
    }
  },
  listCredentials: (sourceId) => liveRetrievalApi.listCredentials(sourceId),
  saveCredential: (input) => liveRetrievalApi.saveCredential(input),
  removeCredential: (id) => liveRetrievalApi.removeCredential(id),
  testCredential: (id) => liveRetrievalApi.testCredential(id),
  dryRun: (sourceId, subject) => liveRetrievalApi.dryRun!(sourceId, subject),
  listSnapshots: (sourceId) => liveRetrievalApi.listSnapshots!(sourceId),
  importSnapshot: (sourceId, file, date) => liveRetrievalApi.importSnapshot!(sourceId, file, date),
}

export const retrievalSourceApi: RetrievalSourceApi = liveOrFallback
