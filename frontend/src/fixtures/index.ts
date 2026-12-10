/**
 * 假数据夹具的入口，实现 DataSource。
 * 六个项目的内容在各项目文件里；这里负责拼装：八项覆盖、待补数据、分析历史、报告、总览，
 * 以及“分析中”的模拟过程（项目五打开时演示一次，其余项目点“重新分析”时走一遍）。
 */
import { displayNameOf } from '@/lib/identity'
import { CATEGORIES, GRADES } from '@/lib/grades'
import { exportReportFile } from '@/lib/report-export'
import {
  ANALYSIS_STEPS,
  type AnalysisReport,
  type AnalysisResult,
  type AnalysisRun,
  type CategoryCoverage,
  type CategoryKey,
  type DataSource,
  type MaterialBoard,
  type MaterialRole,
  type MissingData,
  type OverviewData,
  type ProjectCard,
  type ProjectDetail,
  type RelationGraph,
  type RelationGroup,
  type ReviewInput,
  type ReviewLog,
  type RiskGrade,
  type RunningAnalysis,
  type TenderCheckResult,
} from '@/lib/types/analysis'
import { useAuth } from '@/composables/useAuth'
import { MISSING } from './catalog'
import { p1 } from './p1-lighting'
import { p2 } from './p2-it'
import { p3 } from './p3-property'
import { p4 } from './p4-repair'
import { p5 } from './p5-lighting2'
import { p6 } from './p6-security'
import { TENDER_CHECKS } from './tenderChecks'
import type { ProjectFixture } from './types'

export const FIXTURE_PROJECTS: ProjectFixture[] = [p1, p2, p3, p4, p5, p6]

const byId = new Map(FIXTURE_PROJECTS.map((item) => [item.card.id, item]))
const fixtureOf = (projectId: string): ProjectFixture => {
  const item = byId.get(projectId)
  if (!item) throw new Error('项目不存在')
  return item
}

export class FixtureError extends Error {
  constructor(public readonly code: 'not_found' | 'not_ready') {
    super(code === 'not_found' ? '项目不存在' : '还没有完成过的分析')
  }
}

/* ---------------------------------- 拼装 ---------------------------------- */

const missingOf = (projectId: string, keys: string[]): MissingData[] =>
  keys.map((key) => {
    const spec = MISSING[key]
    if (!spec) throw new Error(`没有登记这种待补数据：${key}`)
    return { ...spec, categories: [...spec.categories], action: { ...spec.action, to: spec.action.to.replace(':id', projectId) } }
  })

/** 八项特征里哪些分析了、命中多少。没有分析到的，以待补数据为准。 */
export const coverageOf = (groups: RelationGroup[], missing: MissingData[]): CategoryCoverage[] =>
  CATEGORIES.map(({ key }) => {
    const gap = missing.find((item) => item.categories.includes(key))
    if (gap) return { key, status: 'unanalysed', hits: 0, missing: gap.label, how: gap.how }
    return { key, status: 'analysed', hits: groups.reduce((sum, group) => sum + group.clues.filter((clue) => clue.category === key).length, 0), missing: null, how: null }
  })

const resultOf = (project: ProjectFixture, startedAt: string, finishedAt: string, runId: string): AnalysisResult | null => {
  if (!project.analysis) return null
  const missing = missingOf(project.card.id, project.missingKeys)
  return {
    ...project.analysis,
    project_id: project.card.id,
    run_id: runId,
    started_at: startedAt,
    finished_at: finishedAt,
    missing,
    categories: coverageOf(project.analysis.groups, missing),
  }
}

/** 仍然算数的关联组：已排除的不计 */
const liveGroups = (project: ProjectFixture): RelationGroup[] =>
  (project.analysis?.groups ?? []).filter((group) => group.review.verdict !== 'excluded')

const clueCount = (groups: RelationGroup[]): number => groups.reduce((sum, group) => sum + group.clue_count, 0)

/** 项目风险等级：取证据最充分的那个关联组；关联组全部排除后是未发现异常 */
const topGrade = (groups: RelationGroup[]): RiskGrade =>
  groups.length ? groups.reduce((best, group) => (GRADES.indexOf(group.grade) < GRADES.indexOf(best) ? group.grade : best), groups[0]!.grade) : '未发现异常'

/** 没有关联组时看分析自己的结论：投标文件不全是暂无法评级，其余是未发现异常 */
const gradeOf = (project: ProjectFixture, groups: RelationGroup[]): RiskGrade => {
  const all = project.analysis?.groups ?? []
  if (groups.length) return topGrade(groups)
  return all.length ? '未发现异常' : (project.analysis?.grade ?? '未发现异常')
}

const hardestOf = (project: ProjectFixture, groups: RelationGroup[]): string | null => {
  const top = [...groups].sort((x, y) => GRADES.indexOf(x.grade) - GRADES.indexOf(y.grade))[0]
  return top?.hardest.text ?? project.card.hardest_evidence ?? null
}

const iso = (ms: number): string => new Date(ms).toISOString()
const addSeconds = (started: string, seconds: number): string => iso(new Date(started).getTime() + seconds * 1000)

/* ---------------------------------- 分析中的模拟 ---------------------------------- */

const STEP_COUNT = ANALYSIS_STEPS.length
const STEP_MS = 6500
const RUN_MS = STEP_COUNT * STEP_MS
const SESSION_KEY = 'sbi:fixture-runs'

interface RunTimes {
  startedAt: number
  finishedAt: number
}

const runs = new Map<string, RunTimes>()

// 同一个标签页里刷新不重来：开始过就按开始的时间算
try {
  const saved = JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? '{}') as Record<string, RunTimes>
  for (const [id, times] of Object.entries(saved)) {
    if (typeof times?.startedAt === 'number' && typeof times?.finishedAt === 'number') runs.set(id, times)
  }
} catch {
  /* 读不出来就当没跑过 */
}

function persist() {
  try {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(Object.fromEntries(runs)))
  } catch {
    /* 存不了就只在内存里记 */
  }
}

function start(project: ProjectFixture): RunTimes {
  const times = { startedAt: Date.now(), finishedAt: Date.now() + RUN_MS }
  runs.set(project.card.id, times)
  persist()
  return times
}

const progressStep = (times: RunTimes): number => Math.min(STEP_COUNT, Math.floor((Date.now() - times.startedAt) / STEP_MS) + 1)

/** 每一步做完后得到什么 */
function stepNotes(project: ProjectFixture): string[] {
  const analysis = project.analysis
  const groups = analysis?.groups ?? []
  const parsed = project.materials.filter((item) => item.parse_status === 'parsed').length
  const judged = analysis?.judgement ? analysis.judgement.supported + analysis.judgement.overruled + analysis.judgement.doubtful : 0
  return [
    `${project.materials.length} 份材料，${parsed} 份解析完成`,
    `比对了 ${project.bidders.length} 家投标人的文档属性与制作信息`,
    analysis ? `正文相似 ${groups.reduce((sum, group) => sum + group.clues.filter((clue) => clue.category === 'B3').length, 0) + analysis.excluded_count} 处，排除公共素材 ${analysis.excluded_count} 处` : '',
    '联系方式、人员与账户比对完成',
    '报价与评分核对完成',
    judged ? `模型判断了 ${judged} 条线索` : '没有需要模型判断的线索',
    groups.length ? `聚成 ${groups.length} 个关联组` : '没有发现关联组',
  ]
}

function progressOf(project: ProjectFixture): RunningAnalysis | null {
  if (project.simulateRunOnOpen && !runs.has(project.card.id)) start(project)
  const times = runs.get(project.card.id)
  if (!times || Date.now() >= times.finishedAt) return null
  const step = progressStep(times)
  const notes = stepNotes(project)
  return {
    run_id: runIdOf(project.card.id, 0),
    project_id: project.card.id,
    project_name: project.card.name,
    step,
    step_count: STEP_COUNT,
    step_name: ANALYSIS_STEPS[step - 1]!,
    elapsed_seconds: Math.floor((Date.now() - times.startedAt) / 1000),
    started_at: iso(times.startedAt),
    steps: ANALYSIS_STEPS.map((name, index) => ({
      name,
      status: index + 1 < step ? 'done' : index + 1 === step ? 'running' : 'waiting',
      note: index + 1 < step ? (notes[index] ?? '') : '',
    })),
    graph: project.analysis?.graph ?? null,
    timeline: project.analysis?.timeline ?? [],
  }
}

/** 历次分析的编号：0 是本次会话里跑的那一次，其余按文件里的顺序 */
const runIdOf = (projectId: string, index: number): string => `${projectId}0${index}`

function runsOf(project: ProjectFixture): AnalysisRun[] {
  const finished: AnalysisRun = {
    id: '',
    started_at: '',
    finished_at: null,
    status: 'finished',
    grade: project.analysis?.grade ?? null,
    group_count: liveGroups(project).length,
    step: STEP_COUNT,
    step_count: STEP_COUNT,
    step_name: '已完成',
  }
  const list: AnalysisRun[] = project.runStartedAt.map((started, index) => ({
    ...finished,
    id: runIdOf(project.card.id, index + 1),
    started_at: started,
    finished_at: addSeconds(started, 104),
  }))
  const times = runs.get(project.card.id)
  if (times) {
    const done = Date.now() >= times.finishedAt
    const step = progressStep(times)
    list.unshift({
      ...finished,
      id: runIdOf(project.card.id, 0),
      started_at: iso(times.startedAt),
      finished_at: done ? iso(times.finishedAt) : null,
      status: done ? 'finished' : 'running',
      step: done ? STEP_COUNT : step,
      step_name: done ? '已完成' : (ANALYSIS_STEPS[step - 1] ?? ''),
    })
  }
  return list
}

/* ---------------------------------- 报告 ---------------------------------- */

const reportOf = (project: ProjectFixture, result: AnalysisResult): AnalysisReport => {
  const groups = liveGroups(project)
  const reviews = groups.flatMap((group) => group.review.history)
  const reviewers = [...new Set(groups.map((group) => group.review.reviewer).filter((name): name is string => Boolean(name)))]
  const reviewedAt = groups.map((group) => group.review.reviewed_at).filter((at): at is string => Boolean(at)).sort()
  const analysed = result.categories.filter((item) => item.status === 'analysed').length
  return {
    project: {
      id: project.card.id,
      name: project.card.name,
      industry: project.card.industry,
      procurement_mode: project.card.procurement_mode,
    },
    run_id: result.run_id,
    generated_at: result.finished_at,
    grade: result.grade,
    summary: {
      bidder_count: project.bidders.length,
      document_count: project.materials.length,
      group_count: groups.length,
      clue_count: clueCount(groups),
      excluded_count: result.excluded_count,
      analysed,
      paragraphs: [
        result.conclusion,
        `共比对 ${project.bidders.length} 家投标人的 ${project.materials.filter((item) => item.role === 'bid').length} 份投标文件，八项特征里分析了 ${analysed} 类，命中 ${clueCount(groups)} 条线索，聚成 ${groups.length} 个关联组。`,
        result.excluded_count ? `另有 ${result.excluded_count} 处相似经判断属于公共素材、统一模板或照录招标文件，不计入。` : '',
        reviews.length
          ? `复核：${reviewers.join('、')}复核了 ${groups.filter((group) => group.review.verdict !== 'pending').length} 个关联组，其中确认 ${groups.filter((group) => group.review.verdict === 'confirmed').length} 个、排除 ${groups.filter((group) => group.review.verdict === 'excluded').length} 个、记为待核 ${groups.filter((group) => group.review.verdict === 'to_verify').length} 个。`
          : '关联组还没有复核。',
      ].filter(Boolean),
    },
    issues: groups.map((group) => ({
      group_id: group.id,
      bidders: group.bidder_names,
      grade: group.grade,
      review_status: group.review.verdict,
      conclusion: group.conclusion,
      clues: group.clues.map((clue) => ({
        id: clue.id,
        title: clue.title,
        category: clue.category,
        grade: clue.grade,
        rule_grade: clue.rule_grade,
        model_opinion: clue.model_opinion,
        fact: clue.fact,
        inference: clue.inference,
        next_step: clue.next_step,
        evidence_ids: clue.evidence.map((item) => item.id),
      })),
    })),
    graph: result.graph,
    unanalysed: result.categories
      .filter((item) => item.status === 'unanalysed')
      .map((item) => ({ category: item.key, reason: `缺${item.missing ?? '数据'}。${item.how ?? ''}` })),
    record: { operator: project.card.owner, reviewer: reviewers.join('、') || null, date: reviewedAt[0] ?? null },
    reviews,
  }
}

/* ---------------------------------- 招标文件体检的模拟 ---------------------------------- */

const tenderRunning = new Set<string>()
const tenderResults = new Map<string, TenderCheckResult>()
const NEVER: TenderCheckResult = { status: 'never', checked_at: null, requirement_count: 0, issues: [] }
/** 还没有体检过的项目，体检之后的结果 */
const TENDER_AFTER_RUN: Record<string, TenderCheckResult> = {
  e5f7a1b9d038: { status: 'done', checked_at: '', requirement_count: 52, issues: [] },
  f28c6d4b0e71: { status: 'done', checked_at: '', requirement_count: 33, issues: [] },
}

/* ---------------------------------- 数据源 ---------------------------------- */

type CardWithGraph = ProjectCard & { graph: RelationGraph | null; reviewed_group_count: number }

function cardOf(project: ProjectFixture, progress: RunningAnalysis | null): CardWithGraph {
  const { card } = project
  const list = runsOf(project)
  const running = Boolean(progress)
  // 第一次分析还在跑的时候没有结果可显示；重新分析时上一回的结果照常显示
  const hasResult = list.some((run) => run.status === 'finished') && Boolean(project.analysis)
  const groups = hasResult ? liveGroups(project) : []
  return {
    ...card,
    source: 'fixture',
    status: running ? 'running' : card.status,
    grade: hasResult ? gradeOf(project, groups) : null,
    group_count: groups.length,
    clue_count: clueCount(groups),
    hardest_evidence: hasResult ? hardestOf(project, groups) : null,
    analysis_count: list.length,
    last_analysis_at: (list.find((run) => run.status === 'finished')?.started_at ?? null) as string | null,
    reviewed_group_count: groups.filter((group) => group.review.verdict !== 'pending').length,
    graph: running ? (progress?.graph ?? null) : (project.analysis?.graph ?? null),
  }
}

const hitsByCategory = (): Array<{ key: CategoryKey; hits: number }> =>
  CATEGORIES.map(({ key }) => ({
    key,
    hits: FIXTURE_PROJECTS.reduce(
      (sum, project) => sum + liveGroups(project).reduce((count, group) => count + group.clues.filter((clue) => clue.category === key).length, 0),
      0,
    ),
  }))

const ROLE_META: Array<{ role: MaterialRole; label: string; purpose: string }> = [
  { role: 'tender', label: '招标文件', purpose: '看资格条件与评分办法，也用来排除照录招标文件的段落' },
  { role: 'bid', label: '投标文件', purpose: '各家投标文件，至少两家才能互相比对' },
  { role: 'platform', label: '平台导出表', purpose: '开标记录里的报价、制作机器码、上传地址、保证金账户' },
  { role: 'evaluation', label: '评标资料', purpose: '评分汇总表与各位专家的评分表' },
]

/** 复核留痕里写谁：登录的人 */
function currentReviewer(): string {
  const user = useAuth().user.value
  return user ? displayNameOf(user) : '池叙白'
}

export const fixtureSource: DataSource = {
  async overview(): Promise<OverviewData> {
    const progress = FIXTURE_PROJECTS.map((project) => progressOf(project))
    const projects = FIXTURE_PROJECTS.map((project, index) => cardOf(project, progress[index]!))
    const pending = FIXTURE_PROJECTS.reduce(
      (sum, project) => sum + liveGroups(project).filter((group) => group.review.verdict === 'pending').length,
      0,
    )
    return {
      metrics: [
        { key: 'projects', label: '项目', value: projects.length, how: '全部项目，含还没有分析的', to: '/projects' },
        { key: 'analyses', label: '分析次数', value: projects.reduce((sum, item) => sum + item.analysis_count, 0), how: '各项目分析次数的和，含进行中的', to: '/projects' },
        { key: 'groups', label: '关联组', value: projects.reduce((sum, item) => sum + item.group_count, 0), how: '分析出的关联组，不含已排除的', to: '/projects?status=reviewing' },
        { key: 'pending_review', label: '待复核', value: pending, how: '还没有复核的关联组', to: '/projects?status=reviewing' },
      ],
      running: progress.filter((item): item is RunningAnalysis => Boolean(item)),
      todo: [
        { key: 'review', label: '待复核关联组', value: pending, to: '/projects?status=reviewing' },
        { key: 'data', label: '待补数据', value: projects.filter((item) => item.status === 'missing_data').length, to: '/projects?status=missing_data' },
      ],
      projects,
      categories: hitsByCategory(),
      reports: projects
        .filter((item) => item.grade && item.last_analysis_at)
        .sort((x, y) => y.last_analysis_at!.localeCompare(x.last_analysis_at!))
        .slice(0, 4)
        .map((item) => ({ project_id: item.id, project_name: item.name, grade: item.grade!, generated_at: item.last_analysis_at!, operator: item.owner })),
      generated_at: new Date().toISOString(),
    }
  },

  async listProjects(): Promise<ProjectCard[]> {
    return FIXTURE_PROJECTS.map((project) => {
      const { graph: _graph, ...card } = cardOf(project, progressOf(project))
      return card
    })
  },

  async getProject(id): Promise<ProjectDetail> {
    const project = fixtureOf(id)
    const { graph: _graph, ...card } = cardOf(project, progressOf(project))
    return { ...card, pack: project.card.pack, can_review: project.card.can_review }
  },

  async getMaterials(id): Promise<MaterialBoard> {
    const project = fixtureOf(id)
    const sections = ROLE_META.map(({ role, label, purpose }) => ({
      role,
      label,
      purpose,
      items: project.materials.filter((item) => item.role === role),
    }))
    const bidders = project.bidders.map((bidder) => ({
      id: bidder.id,
      name: bidder.name,
      document_count: project.materials.filter((item) => item.bidder_id === bidder.id).length,
      ready: project.materials.some((item) => item.bidder_id === bidder.id && item.role === 'bid' && item.parse_status === 'parsed'),
    }))
    return { project_id: id, sections, bidders, missing: missingOf(id, project.missingKeys), ready: bidders.filter((bidder) => bidder.ready).length >= 2 }
  },

  /** 不给编号时取最近一次完成的；正在跑的那一次不算 */
  async getAnalysis(id, runId): Promise<AnalysisResult | null> {
    const project = fixtureOf(id)
    const list = runsOf(project)
    const run = runId ? list.find((item) => item.id === runId) : (list.find((item) => item.status === 'finished') ?? null)
    if (!run) return null
    return resultOf(project, run.started_at, run.finished_at ?? addSeconds(run.started_at, 104), run.id)
  },

  async getProgress(id): Promise<RunningAnalysis | null> {
    return progressOf(fixtureOf(id))
  },

  async listRuns(id): Promise<AnalysisRun[]> {
    return runsOf(fixtureOf(id))
  },

  async startAnalysis(id): Promise<void> {
    start(fixtureOf(id))
  },

  async reviewGroup(id, groupId, input: ReviewInput): Promise<RelationGroup> {
    const project = fixtureOf(id)
    const analysis = project.analysis
    const group = analysis?.groups.find((item) => item.id === groupId)
    if (!analysis || !group) throw new FixtureError('not_found')
    const reviewer = currentReviewer()
    const at = new Date().toISOString()
    const log: ReviewLog = { id: `review-${Date.now()}`, verdict: input.verdict, note: input.note, reviewer, at }
    const state = { verdict: input.verdict, note: input.note, reviewer, reviewed_at: at, history: [] as ReviewLog[] }
    const whole = !input.clue_ids?.length
    if (whole) group.review = { ...state, history: [...group.review.history, log] }
    for (const clue of group.clues) {
      if (whole || input.clue_ids?.includes(clue.id)) clue.review = { ...state, history: [...clue.review.history, log] }
    }
    project.card.reviewed_group_count = analysis.groups.filter((item) => item.review.verdict !== 'pending').length
    if (analysis.groups.every((item) => item.review.verdict !== 'pending')) project.card.status = 'done'
    return group
  },

  async getReport(id, runId): Promise<AnalysisReport> {
    const project = fixtureOf(id)
    const result = await this.getAnalysis(id, runId)
    if (!result) throw new FixtureError('not_ready')
    return reportOf(project, result)
  },

  async exportReport(id, runId, format): Promise<void> {
    await exportReportFile(await this.getReport(id, runId), format)
  },

  async getTenderCheck(id): Promise<TenderCheckResult> {
    fixtureOf(id)
    if (tenderRunning.has(id)) return { status: 'running', checked_at: null, requirement_count: 0, issues: [] }
    return tenderResults.get(id) ?? TENDER_CHECKS[id] ?? NEVER
  },

  async runTenderCheck(id): Promise<TenderCheckResult> {
    fixtureOf(id)
    tenderRunning.add(id)
    window.setTimeout(() => {
      tenderRunning.delete(id)
      const known = TENDER_CHECKS[id]
      const after = TENDER_AFTER_RUN[id]
      tenderResults.set(id, known && known.status !== 'never' ? known : { ...(after ?? NEVER), status: 'done', checked_at: new Date().toISOString() })
    }, 2600)
    return this.getTenderCheck(id)
  },
}
