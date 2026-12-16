/**
 * 真实项目的数据适配：把现有接口（lib/api/project、lib/api/inspection）返回的数据
 * 映射成页面认的类型（lib/types/analysis）。内置项目走夹具（src/fixtures），这里只服务 source: 'live' 的项目。
 *
 * 真实分析的结果是散的线索（Finding[]），这里按线索涉及的投标人组合聚成关联组（RelationGroup），
 * 并生成页面要的关系图谱、八项覆盖、推理时间线与报告。
 */
import { useAuth } from '@/composables/useAuth'
import { ApiError, api, notifyUnauthorized, offlineError, parseError } from '@/lib/api'
import { MISSING } from '@/fixtures/catalog'
import { findingsApi, processApi, requirementsApi, runsApi } from '@/lib/api/inspection'
import { biddersApi, documentsApi, membersApi, projectsApi } from '@/lib/api/project'
import { CATEGORIES, CATEGORY_NAME, GRADES, categoryMeta, gradeWeight } from '@/lib/grades'
import type {
  AnalysisReport,
  AnalysisResult,
  AnalysisRun,
  AnalysisScope,
  AnalysisStep,
  CategoryCoverage,
  CategoryKey,
  Clue,
  ClueWeight,
  DataSource,
  Evidence,
  IndustryKey,
  JudgementCount,
  MaterialBoard,
  MaterialItem,
  MaterialRole,
  MissingData,
  ModelOpinion,
  ProjectCard,
  ProjectDetail,
  ProjectJudgement,
  ReportClue,
  RelationGraph,
  RelationGraphEdge,
  RelationGraphNode,
  RelationGroup,
  ReviewInput,
  ReviewLog,
  ReviewVerdict,
  ReviewVerdictValue,
  RiskGrade,
  RunningAnalysis,
  TenderCheckResult,
  TenderGrade,
  TenderIssue,
} from '@/lib/types/analysis'
import { ANALYSIS_STEPS } from '@/lib/types/analysis'
import type { Bidder, Document, Project } from '@/lib/types/project'
import type { CoverageItem, Finding, Run, RunStep } from '@/lib/types/inspection'

/** 与夹具材料页同一套分区文案，全站一致 */
const ROLE_META: Array<{ role: MaterialRole; label: string; purpose: string }> = [
  { role: 'tender', label: '招标文件', purpose: '看资格条件与评分办法，也用来排除照录招标文件的段落' },
  { role: 'bid', label: '投标文件', purpose: '各家投标文件，至少两家才能互相比对' },
  { role: 'platform', label: '平台导出表', purpose: '开标记录里的报价、制作机器码、上传地址、保证金账户' },
  { role: 'evaluation', label: '评标资料', purpose: '评分汇总表与各位专家的评分表' },
]

/** 法定“视为串通”情形引用的条款：强规则的依据里出现这两条，才算法定情形 */
const STATUTORY_BASIS = /(第三十七条|第四十条)/

const B_KEYS = new Set<string>(CATEGORIES.map((item) => item.key))
const TENDER_KEYS = new Set<string>(['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7'])
/** 招标文件分析的三档结论 */
const TENDER_GRADES = ['重点关注', '疑似风险', '未发现异常'] as const

/* ---------------------------------- 小工具 ---------------------------------- */

const isRiskGrade = (value: string | null | undefined): value is RiskGrade =>
  Boolean(value && (GRADES as readonly string[]).includes(value))

/** 后端给的等级要在五个取值里；不在的按轻重就近归档 */
function normalizeGrade(value: string | null | undefined): RiskGrade | null {
  if (isRiskGrade(value)) return value
  if (!value) return null
  if (value === '重点关注' || value === '重点核查') return '重点核查'
  if (value === '疑似风险' || value === '疑似异常') return '疑似异常'
  if (value === '未发现异常线索') return '未发现异常'
  return '一般关注'
}

const topGradeOf = (grades: RiskGrade[]): RiskGrade | null =>
  grades.length
    ? grades.reduce((best, grade) => (GRADES.indexOf(grade) < GRADES.indexOf(best) ? grade : best), grades[0]!)
    : null

/** 后端模型给的 stance：支持 / 削弱 / 不足以判断，对应页面的 支持 / 推翻 / 存疑 */
/**
 * 模型意见的统一说法。
 *
 * 两个阶段模型的输出不是一回事：标中说的是“支持 / 削弱 / 不足以判断”（对线索的态度），
 * 标前说的是等级（“重点关注 / 疑似风险 / 不构成风险”）。以前只按标中映射，
 * 标前的等级一律被兜成“存疑”，页面上七条条款全显示存疑，看起来像模型没表态。
 */
const modelOpinionOf = (finding: Finding): ModelOpinion | null => {
  const stance = finding.model?.grade
  if (!stance) return null
  // 标中：态度
  if (stance === '支持') return '支持'
  if (stance === '削弱') return '推翻'
  if (stance === '不足以判断') return '存疑'
  // 标前：模型给的等级。与规则等级一致或更重 → 支持；判为不构成风险 → 推翻；其余 → 存疑
  if (finding.stage === 'pre') {
    if (stance === '重点关注' || stance === '疑似风险') return '支持'
    if (stance === '不构成风险' || stance === '未发现异常') return '推翻'
    return '存疑'
  }
  return '存疑'
}

/** 线索在关联组里的分量：法定情形的强规则最硬，其余按规则强度 */
const weightOf = (finding: Finding): ClueWeight => {
  if (finding.rule_strength === 'weak') return 'weak'
  return STATUTORY_BASIS.test(finding.basis) ? 'statutory' : 'strong'
}

/* ---------------------------------- 带时效的记忆 ---------------------------------- */

const memoStore = new Map<string, { at: number; value: Promise<unknown> }>()
function memo<T>(key: string, ttlMs: number, fetch: () => Promise<T>): Promise<T> {
  const hit = memoStore.get(key)
  if (hit && Date.now() - hit.at < ttlMs) return hit.value as Promise<T>
  const value = fetch()
  memoStore.set(key, { at: Date.now(), value })
  return value
}
function dropMemo(prefix: string): void {
  for (const key of [...memoStore.keys()]) if (key.startsWith(prefix)) memoStore.delete(key)
}

/** 正在跑的运行：进度要看步骤，记得短一点 */
const runSteps = (runId: string): Promise<RunStep[]> =>
  memo(`steps:${runId}`, 2500, async () => (await runsApi.get(runId)).steps ?? [])

/** 完成过的运行：线索不会再变（复核走接口后单独失效），记得久一点 */
const finishedFindings = (runId: string): Promise<Finding[]> =>
  memo(`findings:${runId}`, 15000, async () => {
    const detail = await runsApi.get(runId)
    return (detail.findings ?? []).filter((item) => item.channel !== 'excluded')
  })

const excludedOf = (runId: string): Promise<Finding[]> =>
  memo(`excluded:${runId}`, 15000, async () => {
    try {
      const list = await processApi.excluded(runId)
      return list.filter((item) => item.channel === 'excluded')
    } catch {
      return []
    }
  })

const graphDataOf = (runId: string) =>
  memo(`graph:${runId}`, 15000, () => runsApi.graph(runId).catch(() => null))

const requirementCountOf = (projectId: string): Promise<number> =>
  memo(`req:${projectId}`, 60000, async () => {
    try {
      const page = await requirementsApi.list(projectId)
      return page.total ?? 0
    } catch {
      return 0
    }
  })

const projectNameOf = (projectId: string): Promise<string> =>
  memo(`name:${projectId}`, 60000, () => projectsApi.get(projectId).then((project) => project.name))

const refreshRun = (runId: string): Promise<Finding[]> => {
  dropMemo(`findings:${runId}`)
  dropMemo(`excluded:${runId}`)
  dropMemo(`graph:${runId}`)
  return finishedFindings(runId)
}

/* ---------------------------------- 运行与状态 ---------------------------------- */

const midRuns = (runs: Run[]): Run[] => runs.filter((run) => run.stage === 'mid')
const preRuns = (runs: Run[]): Run[] => runs.filter((run) => run.stage === 'pre')
const latestFinishedMid = (runs: Run[]): Run | null => midRuns(runs).find((run) => run.status === 'succeeded') ?? null
const hasActiveRun = (runs: Run[]): boolean => runs.some((run) => run.status === 'queued' || run.status === 'running')

/** 引擎给的项目评级；还没有分析过为 null */
function projectGradeOf(runs: Run[]): RiskGrade | null {
  const rating = latestFinishedMid(runs)?.summary?.rating
  return typeof rating === 'string' && isRiskGrade(rating) ? rating : null
}

/**
 * 项目风险等级：以引擎按判定表评出来的为准，不因为缺平台导出表而放弃评级。
 * 早期的运行没有记评级，才退回按关联组里最高的那个。
 */
function gradeWithGroups(runs: Run[], groups: RelationGroup[]): RiskGrade | null {
  return projectGradeOf(runs) ?? topGradeOf(groups.map((group) => group.grade)) ?? null
}

/** 项目状态：有在跑的分析是分析中；其余按有没有完成过的分析与待复核的组推 */
function statusOf(runs: Run[], stage: string, pendingGroups: number): ProjectCard['status'] {
  if (hasActiveRun(runs)) return 'running'
  if (stage === 'archived') return 'done'
  if (!latestFinishedMid(runs)) return 'preparing'
  return pendingGroups > 0 ? 'reviewing' : 'done'
}

/* ---------------------------------- 线索 ---------------------------------- */

/** 一条线索 = 一条 Finding 映射成三问。证据没有夹具那种页面内容，原文对照由页面用阅读器打开。
 *  默认只收投标文件分析的类别；招标文件分析传自己的七个类别 */
function clueOf(finding: Finding, categories: Set<string> = B_KEYS): Clue | null {
  if (!categories.has(finding.category)) return null
  const grade = normalizeGrade(finding.grade) ?? '暂无法评级'
  return {
    id: finding.id,
    rule_id: finding.rule_id,
    category: finding.category as CategoryKey,
    title: finding.title,
    grade,
    rule_grade: normalizeGrade(finding.grade) ?? grade,
    model_opinion: modelOpinionOf(finding),
    model_reason: finding.model?.reason ?? null,
    model_confidence: finding.model?.confidence ?? null,
    fusion_decision: finding.fusion?.decision ?? null,
    reason: finding.reason,
    other_explanations: finding.other_explanations,
    suggestion: finding.suggestion,
    basis: finding.basis,
    weight: weightOf(finding),
    evidence: finding.evidence.map((item, index): Evidence => {
      const meta = (item.quote ?? '').startsWith('文档属性')
      return {
        id: `${finding.id}-e-${index}`,
        kind: meta ? 'meta' : 'text',
        document_id: item.document_id,
        file_name: item.file_name,
        bidder_id: item.bidder_id,
        bidder_name: item.bidder_name,
        page_no: item.page_no,
        locator: meta ? '文档属性' : item.page_no ? `第 ${item.page_no} 页` : '原文',
        quote: item.quote,
        bbox: item.bbox,
        page: null,
      }
    }),
    fact:
      finding.fact ||
      finding.evidence
        .map((item) => (item.quote ?? '').trim())
        .filter(Boolean)
        .slice(0, 2)
        .map((quote) => (quote.length > 60 ? `${quote.slice(0, 60)}…` : quote))
        .join('；'),
    inference: [finding.reason, finding.other_explanations].filter(Boolean).join(' '),
    next_step: finding.suggestion,
    review: {
      verdict: reviewVerdictOf(finding),
      note: finding.review_note ?? '',
      reviewer: finding.reviewer,
      reviewed_at: finding.reviewed_at,
      history: (finding.review_history ?? []).map(reviewLogOf),
    },
  }
}

/**
 * 证据编号按分析结果统一重排成 E-01、E-02…：界面上不出现内部编号。
 * 引文里的 ISO 时间换成“2026-01-10 09:12”这种写法。
 */
const prettyQuote = (text: string): string =>
  text.replace(/(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?(?:\.\d+)?Z?/g, '$1 $2')

/** 证据上只写了投标人名称、没有编号的（平台导出表、企业信息快照里的证据），按名称对回投标人；
 *  关联组、图谱与清单都按编号认人，不对回去会漏掉投标人 */
function resolveBidderIds(clues: Clue[], bidders: Bidder[]): Clue[] {
  const byName = new Map(bidders.map((bidder) => [bidder.name, bidder.id]))
  for (const clue of clues) {
    clue.evidence = clue.evidence.map((item) =>
      item.bidder_id || !item.bidder_name || !byName.has(item.bidder_name) ? item : { ...item, bidder_id: byName.get(item.bidder_name) ?? null },
    )
  }
  return clues
}

function cluesOf(findings: Finding[], categories: Set<string> = B_KEYS): Clue[] {
  const clues = findings.map((item) => clueOf(item, categories)).filter((item): item is Clue => Boolean(item))
  let n = 0
  for (const clue of clues) {
    clue.evidence = clue.evidence.map((item) => {
      n += 1
      return { ...item, id: `E-${String(n).padStart(2, '0')}`, quote: prettyQuote(item.quote ?? '') }
    })
    clue.fact = prettyQuote(clue.fact)
  }
  return clues
}

/* ---------------------------------- 复核状态 ---------------------------------- */

const PENDING_NOTE = '【待核】'

/** 后端只有采纳、驳回、改判三种；“待核”用采纳加标记保存，读回来还原 */
function reviewVerdictOf(finding: Finding): ReviewVerdictValue {
  if (finding.review_status === 'pending') return 'pending'
  if (finding.review_status === 'rejected') return 'excluded'
  return (finding.review_note ?? '').startsWith(PENDING_NOTE) ? 'to_verify' : 'confirmed'
}

function reviewLogOf(record: { id: number; action: string; note: string; reviewer: string | null; created_at: string }): ReviewLog {
  const verdict: ReviewVerdict =
    record.note.startsWith(PENDING_NOTE) || record.action === 'regrade'
      ? 'to_verify'
      : record.action === 'reject'
        ? 'excluded'
        : 'confirmed'
  return { id: String(record.id), verdict, note: record.note, reviewer: record.reviewer ?? '未记录', at: record.created_at }
}

/** 一组线索的复核状态：全部没复核是待复核；复核过的取最近一条 */
function groupReviewOf(clues: Clue[]) {
  const reviewed = clues.filter((clue) => clue.review.verdict !== 'pending')
  if (!reviewed.length) {
    return { verdict: 'pending' as ReviewVerdictValue, note: '', reviewer: null, reviewed_at: null, history: [] as ReviewLog[] }
  }
  const last = reviewed.reduce((best, clue) => ((clue.review.reviewed_at ?? '') > (best.review.reviewed_at ?? '') ? clue : best))
  const history = clues
    .flatMap((clue) => clue.review.history)
    .sort((a, b) => b.at.localeCompare(a.at))
  return { ...last.review, history }
}

/* ---------------------------------- 关联组与图谱 ---------------------------------- */

/** 线索按投标人组合聚组：同一组投标人之间的线索合成一个关联组（与后端评级用同一把尺子） */
function comboKey(clue: Clue): string {
  const ids = [...new Set(clue.evidence.map((item) => item.bidder_id).filter((id): id is string => Boolean(id)))].sort()
  if (ids.length) return ids.join('|')
  const names = [...new Set(clue.evidence.map((item) => item.bidder_name).filter(Boolean))].sort()
  return names.length ? names.join('|') : '未标明投标人'
}

function bidderNamesOf(clues: Clue[], bidders: Bidder[]): Array<{ id: string; name: string }> {
  const byId = new Map(bidders.map((bidder) => [bidder.id, bidder.name]))
  const found = new Map<string, string>()
  for (const clue of clues) {
    for (const item of clue.evidence) {
      if (item.bidder_id && !found.has(item.bidder_id)) {
        found.set(item.bidder_id, byId.get(item.bidder_id) ?? item.bidder_name ?? item.bidder_id)
      }
    }
  }
  return [...found.entries()].map(([id, name]) => ({ id, name }))
}

/**
 * 一条线索直不直白：文档属性、账号、时间、账户这类一句话能说清的证据排在前面；
 * 大段文字相似、图片相同排在后面（要读者自己判断像不像）。
 */
const PLAIN_ORDER = ['B1-03', 'B1-06', 'B1-01', 'B10-01', 'B2-02', 'B2-03', 'B1-07', 'B1-02', 'B4-01', 'B1-04', 'B6-01', 'B3-06', 'B3-01', 'B3-04']
const plainnessOf = (clue: Clue): number => {
  const index = PLAIN_ORDER.indexOf(clue.rule_id)
  return index === -1 ? 0 : PLAIN_ORDER.length - index
}

/** 一条线索的一句话：规则名去掉后面的公司名，括号里补上证据要点（作者的账号、创建时间、公司属性等） */
function hardestTextOf(clue: Clue): string {
  const title = clue.title.replace(/（[^（）]*）\s*$/, '').trim()
  // 证据的引文形如“文档属性 · 作者：张工”“联系人：张某；”：取冒号后面的值
  const values = clue.evidence
    .map((item) => (item.quote ?? '').replace(/^文档属性\s*·\s*/, '').replace(/[；;]$/, '').trim())
    .map((text) => {
      const colon = text.search(/[：:]/)
      return colon === -1 ? text : text.slice(colon + 1).trim()
    })
    .filter(Boolean)
  // 标题本身已经说清事实（相差几分钟、作者相同、同一把锁）时，不再补两个时间戳，免得又长又难读
  if (/相差|相同|一致|同一个|同一把|重合|同源/.test(title)) return title
  if (!values.length) return title
  // 两条证据的值不同（比如两个创建时间）时，用“、”把两个值都写出来；相同就只写一次
  const brief = values.length >= 2 && values[0] !== values[1] ? `${values[0]} 与 ${values[1]}` : values[0]!
  const short = brief.length > 34 ? `${brief.slice(0, 34)}…` : brief
  return title.includes(short) ? title : `${title}：${short}`
}

function buildGroups(clues: Clue[], bidders: Bidder[]): RelationGroup[] {
  const buckets = new Map<string, Clue[]>()
  for (const clue of clues) {
    const key = comboKey(clue)
    const bucket = buckets.get(key)
    if (bucket) bucket.push(clue)
    else buckets.set(key, [clue])
  }
  const groups: RelationGroup[] = []
  for (const [key, bucket] of buckets) {
    const biddersInGroup = bidderNamesOf(bucket, bidders)
    const ids = biddersInGroup.map((item) => item.id)
    const names = biddersInGroup.map((item) => item.name)
    const grade = topGradeOf(bucket.map((clue) => clue.grade)) ?? '暂无法评级'
    const subjectCategories = [...new Set(bucket.filter((clue) => categoryMeta(clue.category).kind === 'subject').map((clue) => clue.category))]
    const behaviorCategories = [...new Set(bucket.filter((clue) => categoryMeta(clue.category).kind === 'behavior').map((clue) => clue.category))]
    const statutory = bucket.some((clue) => clue.weight === 'statutory')
    const hardestClue = [...bucket].sort(
      (a, b) =>
        GRADES.indexOf(a.grade) - GRADES.indexOf(b.grade) ||
        plainnessOf(b) - plainnessOf(a) ||
        b.evidence.length - a.evidence.length,
    )[0]!
    const hardestEvidence = hardestClue.evidence[0]
    const reviewed = bucket.filter((clue) => clue.review.verdict !== 'pending').length
    groups.push({
      id: `g-${ids.length ? ids.join('-') : key}`,
      bidder_ids: ids,
      bidder_names: names,
      grade,
      subject_categories: subjectCategories.length,
      behavior_categories: behaviorCategories.length,
      statutory,
      hardest: {
        clue_id: hardestClue.id,
        evidence_id: hardestEvidence?.id ?? hardestClue.id,
        text: hardestTextOf(hardestClue),
      },
      clue_count: bucket.length,
      clues: bucket,
      conclusion:
        `${names.join('、') || '未标明投标人'}之间存在 ${subjectCategories.length + behaviorCategories.length} 类特征、${bucket.length} 条线索` +
        (statutory ? '，其中包含法定“视为串通”情形' : '') +
        `，线索等级最高为${grade}。${hardestClue.title}。` +
        (reviewed ? `已复核 ${reviewed} 条。` : '还没有复核。'),
      missing: [],
      review: groupReviewOf(bucket),
    })
  }
  return groups.sort((a, b) => GRADES.indexOf(a.grade) - GRADES.indexOf(b.grade) || b.clue_count - a.clue_count)
}


/**
 * 按项目级研判里的关联组归并线索：每个组带参与主体、证据链引用的线索序号（[1][2]…）与研判要点。
 * 线索序号对应研判时看到的线索清单；每条线索只归入一个组，研判没覆盖到的线索按投标人组合另立一组，保证不丢。
 * 没有项目级研判的旧运行返回 null，由调用方退回按投标人组合聚组。
 */
function synthesisGroups(clues: Clue[], bidders: Bidder[], synthesis: ProjectJudgement | null): RelationGroup[] | null {
  if (!synthesis || !synthesis.available || !synthesis.groups.length || !synthesis.clueIndex.length) return null
  const byN = new Map<number, Clue>()
  const byId = new Map(clues.map((clue) => [clue.id, clue]))
  const nByFinding = new Map<string, number>()
  const normalizeTitle = (title: string) => title.replace(/\s+/g, ' ').trim()
  for (const item of synthesis.clueIndex) {
    if (byN.has(item.n)) continue
    let clue: Clue | null = null
    if (item.finding_id !== undefined) {
      // 新运行只认 ID；ID 不存在时不能退回同规则的另一条。
      clue = byId.get(item.finding_id) ?? null
    } else {
      // 历史 describe 标题可能截断，但候选必须唯一；同规则、重复标题均不猜。
      const title = normalizeTitle(item.title)
      const candidates = clues.filter(
        (candidate) =>
          candidate.rule_id === item.rule_id &&
          Boolean(title) &&
          (normalizeTitle(candidate.title) === title || normalizeTitle(candidate.title).startsWith(title)),
      )
      clue = candidates.length === 1 ? candidates[0]! : null
    }
    if (clue) {
      byN.set(item.n, clue)
      nByFinding.set(clue.id, item.n)
    }
  }
  if (!byN.size) return null
  const pointNumbers = (point: ProjectJudgement['points'][number]): number[] => {
    if (point.finding_ids === undefined) return point.clues
    return point.finding_ids.map((id) => nByFinding.get(id)).filter((n): n is number => n !== undefined)
  }
  const bidderNames = bidders.map((bidder) => bidder.name)
  const namesOf = (n: number): string[] => {
    const clue = byN.get(n)
    if (!clue) return []
    const fromEvidence = clue.evidence.map((item) => item.bidder_name).filter((name): name is string => Boolean(name))
    const fromTitle = bidderNames.filter((name) => clue.title.includes(name))
    return [...new Set([...fromEvidence, ...fromTitle])]
  }
  const refsOf = (text: string): number[] => [...text.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])).filter((n) => byN.has(n))
  const working = synthesis.groups.map((group) => ({
    ...group,
    chainClues: refsOf(group.chain),
    pointClues: [] as number[],
  }))
  for (const point of synthesis.points) {
    const numbers = pointNumbers(point)
    const names = [...new Set(numbers.flatMap(namesOf))]
    if (!names.length) continue
    const candidates = working.filter((group) => names.every((name) => group.parties.includes(name)))
    if (!candidates.length) continue
    const overlap = new Map(candidates.map((group) => [group, numbers.filter((n) => group.chainClues.includes(n)).length]))
    const best = Math.max(...overlap.values())
    const pricing = numbers.some((n) => ['B3-06', 'B3-07', 'B3-08'].includes(byN.get(n)?.rule_id ?? ''))
    const selected =
      best > 0
        ? candidates.filter((group) => overlap.get(group) === best)
        : pricing
          ? candidates.filter((group) => group.parties.length === Math.max(...candidates.map((item) => item.parties.length)))
          : candidates.filter((group) => group.parties.length === names.length)
    if (selected.length === 1) selected[0]!.pointClues.push(...numbers)
  }

  const claimed = new Set(working.flatMap((group) => [...group.chainClues, ...group.pointClues]))
  // 模型有时只给组名和主体，不写 [n]。先按主体集合补齐这些组，避免退回后重复拆组。
  for (const group of working) {
    if (group.chainClues.length || group.pointClues.length) continue
    const parties = new Set(group.parties)
    const inferred = clues
      .filter((clue) => {
        const n = nByFinding.get(clue.id)
        if (!n || claimed.has(n)) return false
        const names = namesOf(n)
        return names.length > 0 && names.every((name) => parties.has(name))
      })
      .map((clue) => nByFinding.get(clue.id)!)
    group.pointClues.push(...inferred)
    inferred.forEach((n) => claimed.add(n))
  }
  // 报价等差、前两名接近和离散度是同一组统计证据；主体集合更大的统计行也归入对应报价组。
  for (const [n, clue] of byN) {
    if (claimed.has(n) || !['B3-06', 'B3-07', 'B3-08'].includes(clue.rule_id)) continue
    const names = namesOf(n)
    let selected: (typeof working)[number] | null = null
    let overlap = 0
    for (const group of working) {
      const count = group.parties.filter((name) => names.includes(name)).length
      if (count > overlap) {
        selected = group
        overlap = count
      }
    }
    if (selected && overlap > 0) {
      selected.pointClues.push(n)
      claimed.add(n)
    }
  }

  const used = new Set<string>()
  const out: RelationGroup[] = []
  for (const group of working) {
    const numbers = [...new Set([...group.chainClues, ...group.pointClues])].sort((a, b) => a - b)
    const members = numbers.map((n) => byN.get(n)).filter((clue): clue is Clue => Boolean(clue) && !used.has(clue!.id))
    if (!members.length) continue
    members.forEach((clue) => used.add(clue.id))
    // 参与主体以研判组为准，映射回投标人编号；有证据线索里出现而研判组没列出的主体不额外带入
    const partyIds = group.parties
      .map((name) => bidders.find((bidder) => bidder.name === name)?.id ?? null)
      .filter((id): id is string => Boolean(id))
    const partyNames = group.parties.filter((name) => bidders.some((bidder) => bidder.name === name))
    out.push(groupFrom(members, partyIds.length ? partyIds : undefined, partyNames.length ? partyNames : undefined))
  }
  if (!out.length) return null
  const rest = clues.filter((clue) => !used.has(clue.id))
  if (rest.length) out.push(...buildGroups(rest, bidders))
  return out
}

/** 由一组线索与可选的主体名单拼出关联组（复核状态按线索汇总） */
function groupFrom(bucket: Clue[], ids?: string[], names?: string[]): RelationGroup {
  const grade = topGradeOf(bucket.map((clue) => clue.grade)) ?? '暂无法评级'
  const subjectCategories = [...new Set(bucket.filter((clue) => categoryMeta(clue.category).kind === 'subject').map((clue) => clue.category))]
  const behaviorCategories = [...new Set(bucket.filter((clue) => categoryMeta(clue.category).kind === 'behavior').map((clue) => clue.category))]
  const statutory = bucket.some((clue) => clue.weight === 'statutory')
  const hardestClue = [...bucket].sort(
    (a, b) =>
      GRADES.indexOf(a.grade) - GRADES.indexOf(b.grade) ||
      plainnessOf(b) - plainnessOf(a) ||
      b.evidence.length - a.evidence.length,
  )[0]!
  const hardestEvidence = hardestClue.evidence[0]
  const reviewed = bucket.filter((clue) => clue.review.verdict !== 'pending').length
  const partyIds = ids ?? [...new Set(bucket.flatMap((clue) => clue.evidence.map((item) => item.bidder_id).filter((id): id is string => Boolean(id))))]
  const partyNames = names ?? [...new Set(bucket.flatMap((clue) => clue.evidence.map((item) => item.bidder_name).filter((name): name is string => Boolean(name))))]
  return {
    id: `g-${partyIds.length ? partyIds.join('-') : bucket[0]!.id}`,
    bidder_ids: partyIds,
    bidder_names: partyNames,
    grade,
    subject_categories: subjectCategories.length,
    behavior_categories: behaviorCategories.length,
    statutory,
    hardest: {
      clue_id: hardestClue.id,
      evidence_id: hardestEvidence?.id ?? hardestClue.id,
      text: hardestTextOf(hardestClue),
    },
    clue_count: bucket.length,
    clues: bucket,
    conclusion:
      `${partyNames.join('、') || '未标明投标人'}之间存在 ${subjectCategories.length + behaviorCategories.length} 类特征、${bucket.length} 条线索` +
      (statutory ? '，其中包含法定“视为串通”情形' : '') +
      `，线索等级最高为${grade}。${hardestClue.title}。` +
      (reviewed ? `已复核 ${reviewed} 条。` : '还没有复核。'),
    missing: [],
    review: groupReviewOf(bucket),
  }
}

/** 关系图谱：投标人节点，两个投标人之间每类特征一条连线 */
function buildGraph(groups: RelationGroup[], bidders: Bidder[]): RelationGraph {
  const byId = new Map(bidders.map((bidder) => [bidder.id, bidder]))
  const nodes = new Map<string, RelationGraphNode>()
  const edges = new Map<string, RelationGraphEdge>()
  const clues = groups.flatMap((group) => group.clues)

  for (const clue of clues) {
    for (const item of clue.evidence) {
      if (!item.bidder_id || nodes.has(item.bidder_id)) continue
      const name = byId.get(item.bidder_id)?.name ?? item.bidder_name ?? item.bidder_id
      nodes.set(item.bidder_id, { id: item.bidder_id, kind: 'bidder', label: name, bidder_id: item.bidder_id, grade: null, sub: '' })
    }
  }
  for (const node of nodes.values()) {
    const own = clues.filter((clue) => clue.evidence.some((item) => item.bidder_id === node.id))
    node.grade = topGradeOf(own.map((clue) => clue.grade))
    node.sub = own.length ? `线索 ${own.length} 条` : undefined
  }

  for (const clue of clues) {
    const ids = [...new Set(clue.evidence.map((item) => item.bidder_id).filter((id): id is string => Boolean(id)))].sort()
    for (let i = 0; i < ids.length; i += 1) {
      for (let j = i + 1; j < ids.length; j += 1) {
        const edgeId = `${ids[i]!}~${ids[j]!}~${clue.category}`
        const existing = edges.get(edgeId)
        if (existing) {
          existing.clue_ids.push(clue.id)
          existing.count += 1
          existing.evidence_ids.push(...clue.evidence.map((item) => item.id))
          if (GRADES.indexOf(clue.grade) < GRADES.indexOf(existing.grade)) {
            existing.grade = clue.grade
            existing.weight = gradeWeight(clue.grade)
          }
        } else {
          edges.set(edgeId, {
            id: edgeId,
            source: ids[i]!,
            target: ids[j]!,
            clue_ids: [clue.id],
            evidence_ids: clue.evidence.map((item) => item.id),
            category: clue.category,
            count: 1,
            weight: gradeWeight(clue.grade),
            grade: clue.grade,
          })
        }
      }
    }
  }

  return { nodes: [...nodes.values()], edges: [...edges.values()] }
}

/** 关联组数：从图谱的连线推（连过的投标人连成一个组）；没有图谱时为 0 */
async function groupCountOf(runId: string): Promise<number> {
  const graph = await graphDataOf(runId)
  if (!graph?.edges?.length) return 0
  const parent = new Map<string, string>()
  const find = (id: string): string => {
    const root = parent.get(id)
    if (root === undefined || root === id) {
      parent.set(id, root ?? id)
      return root ?? id
    }
    return find(root)
  }
  for (const edge of graph.edges) {
    const a = find(edge.source)
    const b = find(edge.target)
    if (a !== b) parent.set(a, b)
  }
  return new Set([...parent.keys()].map((id) => find(id))).size
}

/* ---------------------------------- 八项覆盖与待补数据 ---------------------------------- */

function missingSpecPush(missing: MissingData[], projectId: string, key: string): void {
  const spec = MISSING[key]
  if (!spec || missing.some((item) => item.key === key)) return
  missing.push({ ...spec, categories: [...spec.categories], action: { ...spec.action, to: spec.action.to.replace(':id', projectId) } })
}

/** 待补数据：材料缺什么、还有哪些类没核，都换算成“缺什么、补了能分析什么” */
function missingOf(projectId: string, documents: Document[], coverage: CoverageItem[] | null): MissingData[] {
  const missing: MissingData[] = []
  const bids = documents.filter((item) => item.role === 'bid')
  const board = {
    platform: documents.some((item) => item.role === 'platform'),
    evaluation: documents.some((item) => item.role === 'evaluation'),
    parsedBids: bids.filter((item) => item.parse_status === 'parsed').length,
    failed: documents.some((item) => item.parse_status === 'failed'),
  }
  if (!board.platform) missingSpecPush(missing, projectId, 'platform')
  if (board.failed) missingSpecPush(missing, projectId, 'scan')
  if (board.parsedBids < 2) missingSpecPush(missing, projectId, 'bids')
  if (!board.evaluation) missingSpecPush(missing, projectId, 'evaluation')
  for (const row of coverage ?? []) {
    if (row.status !== '未核') continue
    if (row.category === 'B6') missingSpecPush(missing, projectId, 'registry')
    else if (row.category === 'B7' || row.category === 'B8') missingSpecPush(missing, projectId, 'history')
    else if (row.category === 'B5') missingSpecPush(missing, projectId, 'evaluation')
  }
  return missing
}

/** 八项覆盖：优先用运行自带的覆盖行；没有时按线索算 */
function coverageOf(clues: Clue[], coverage: CoverageItem[] | null, missing: MissingData[]): CategoryCoverage[] {
  const hits = (key: CategoryKey) => clues.filter((clue) => clue.category === key).length
  if (coverage?.length) {
    return CATEGORIES.map(({ key }) => {
      const row = coverage.find((item) => item.category === key)
      if (!row) return { key, status: 'analysed' as const, hits: hits(key), missing: null, how: null }
      if (row.status === '未核' && hits(key) === 0) {
        const gap = missing.find((item) => item.categories.includes(key))
        return {
          key,
          status: 'unanalysed' as const,
          hits: 0,
          missing: gap?.label ?? row.missing ?? '缺对照材料',
          how: gap?.how ?? row.missing ?? '补齐材料后重新分析',
        }
      }
      return { key, status: 'analysed' as const, hits: row.findings || hits(key), missing: null, how: null }
    })
  }
  return CATEGORIES.map(({ key }) => ({ key, status: 'analysed' as const, hits: hits(key), missing: null, how: null }))
}

/* ---------------------------------- 项目与材料 ---------------------------------- */

async function ownerOf(projectId: string): Promise<{ owner: string; reviewer: string | null }> {
  try {
    const members = await memo(`members:${projectId}`, 15000, () => membersApi.list(projectId))
    const name = (member: { display_name: string; username: string }) => member.display_name || member.username
    const owner = members.find((member) => member.role_in_project === 'owner')
    const reviewer = members.find((member) => member.role_in_project === 'reviewer')
    return { owner: owner ? name(owner) : '', reviewer: reviewer ? name(reviewer) : null }
  } catch {
    return { owner: '', reviewer: null }
  }
}

async function projectCardOf(project: Project): Promise<ProjectCard> {
  const [runs, members, biddersPage] = await Promise.all([
    runsApi.list(project.id).catch(() => [] as Run[]),
    ownerOf(project.id),
    biddersApi.list(project.id).catch(() => ({ items: [] as Bidder[], total: 0 })),
  ])
  const run = latestFinishedMid(runs)
  const clues = run ? resolveBidderIds(cluesOf(await finishedFindings(run.id).catch(() => [] as Finding[])), biddersPage.items ?? []) : []
  const groups = buildGroups(clues, biddersPage.items ?? [])
  const pending = groups.filter((group) => group.review.verdict === 'pending').length
  return {
    id: project.id,
    name: project.name,
    industry: (project.industry ?? null) as unknown as IndustryKey,
    industry_name: project.industry_name ?? null,
    procurement_mode: project.procurement_mode ?? '未填写',
    group: project.group_name || '未分组',
    owner: members.owner || '未指定',
    bidder_count: project.bidder_count,
    document_count: project.document_count,
    status: statusOf(runs, project.stage, pending),
    grade: gradeWithGroups(runs, groups),
    group_count: groups.length,
    clue_count: clues.length,
    hardest_evidence: groups[0]?.hardest.text ?? null,
    analysis_count: midRuns(runs).length,
    last_analysis_at: run?.started_at ?? null,
    created_at: project.created_at,
    source: 'live',
  }
}

function materialItemOf(document: Document): MaterialItem {
  return {
    id: document.id,
    role: document.role,
    title: document.title,
    file_name: document.file_name,
    bidder_id: document.bidder_id,
    bidder_name: document.bidder_name,
    page_count: document.page_count,
    size: document.size,
    parse_status: document.parse_status,
    version: document.version,
    uploaded_at: document.created_at,
    mime: document.mime,
  }
}

const biddersOf = async (projectId: string): Promise<Bidder[]> =>
  biddersApi.list(projectId).then((page) => page.items ?? []).catch(() => [] as Bidder[])

const documentsOf = async (projectId: string): Promise<Document[]> =>
  documentsApi.list(projectId).then((page) => page.items ?? []).catch(() => [] as Document[])

/* ---------------------------------- 分析结果 ---------------------------------- */

/** 运行摘要里的分析范围；字段不全时当作没有，不在界面上编一个 */
function scopeOf(raw: unknown): AnalysisScope | null {
  if (!raw || typeof raw !== 'object') return null
  const row = raw as Record<string, unknown>
  if (row.level !== 'preliminary' && row.level !== 'complete') return null
  return {
    level: row.level,
    analysed: Number(row.analysed ?? 0),
    total: Number(row.total ?? 0),
    analysed_names: Array.isArray(row.analysed_names) ? (row.analysed_names as string[]) : [],
    missing_names: Array.isArray(row.missing_names) ? (row.missing_names as string[]) : [],
  }
}

function judgementOf(clues: Clue[]): JudgementCount | null {
  const judged = clues.filter((clue) => clue.model_opinion)
  if (!judged.length) return null
  return {
    supported: judged.filter((clue) => clue.model_opinion === '支持').length,
    overruled: judged.filter((clue) => clue.model_opinion === '推翻').length,
    doubtful: judged.filter((clue) => clue.model_opinion === '存疑').length,
  }
}

/** 推理时间线：按已有的线索写假设、取证、结论与没分析到的地方 */
function timelineOf(clues: Clue[], groups: RelationGroup[], coverage: CoverageItem[] | null, bidderCount: number): AnalysisStep[] {
  const unanalysed = (coverage ?? []).find((item) => item.status === '未核')
  const steps: AnalysisStep[] = [
    {
      id: 't-hypothesis',
      kind: 'hypothesis',
      text: `先假设各家投标人独立编制投标文件，主体与行为特征互不重合；用 ${bidderCount} 家投标人的材料验证这个假设。`,
      evidence_ids: [],
    },
    {
      id: 't-evidence',
      kind: 'evidence',
      text: `逐条比对文档属性、联系方式、正文与报价，命中 ${clues.length} 条线索，聚成 ${groups.length} 个关联组。`,
      evidence_ids: clues.slice(0, 6).flatMap((clue) => clue.evidence.slice(0, 2).map((item) => item.id)),
    },
  ]
  steps.push({
    id: 't-conclusion',
    kind: 'conclusion',
    text: groups.length
      ? `${groups[0]!.bidder_names.join('、')}的线索最集中：${groups[0]!.hardest.text}，关联组定为${groups[0]!.grade}。`
      : clues.length
        ? '线索零散，还没有聚成关联组。'
        : '已查范围内没有命中线索。',
    evidence_ids: groups.length ? [groups[0]!.hardest.evidence_id] : [],
  })
  steps.push({
    id: 't-missing',
    kind: 'missing',
    text: unanalysed?.missing ? `${unanalysed.missing}，「${categoryNameOf(unanalysed.category)}」没有分析到。` : '八项特征在已查范围内都已分析。',
    evidence_ids: [],
  })
  return steps
}

const categoryNameOf = (key: string): string => CATEGORIES.find((item) => item.key === key)?.name ?? key

/** 运行摘要里的项目级智能研判；不是这个形状（旧运行、字段缺失）就当作没有 */
function synthesisOf(raw: unknown): ProjectJudgement | null {
  if (!raw || typeof raw !== 'object') return null
  const source = raw as Record<string, unknown>
  if (typeof source.available !== 'boolean' || typeof source.headline !== 'string') return null
  const rows = Array.isArray(source.clues) ? source.clues : []
  return {
    available: source.available,
    reason: typeof source.reason === 'string' ? source.reason : '',
    headline: source.headline,
    points: (Array.isArray(source.points) ? source.points : [])
      .filter((point) => point && typeof point.text === 'string')
      .map((point) => ({
        text: point.text,
        clues: Array.isArray(point.clues) ? point.clues.filter((n: unknown) => Number.isInteger(n)) : [],
        ...(Object.prototype.hasOwnProperty.call(point, 'finding_ids')
          ? { finding_ids: Array.isArray(point.finding_ids) ? point.finding_ids.filter((id: unknown): id is string => typeof id === 'string' && Boolean(id)) : [] }
          : {}),
      })),
    groups: (Array.isArray(source.groups) ? source.groups : [])
      .filter((group) => Array.isArray(group.parties) && group.parties.length >= 2 && typeof group.chain === 'string')
      .map((group) => ({
        parties: group.parties as string[],
        chain: group.chain,
        assessment: typeof group.assessment === 'string' ? group.assessment : '',
        next: typeof group.next === 'string' ? group.next : '',
      })),
    next_steps: (Array.isArray(source.next_steps) ? source.next_steps : []).filter((step): step is string => typeof step === 'string'),
    search_suggestions: (Array.isArray(source.search_suggestions) ? source.search_suggestions : [])
      .filter((item) => item && typeof item.query === 'string')
      .map((item) => ({
        target: typeof item.target === 'string' ? item.target : '',
        query: item.query,
        why: typeof item.why === 'string' ? item.why : '',
      })),
    stage: typeof source.stage === 'string' ? source.stage : '',
    clueIndex: rows
      .filter((row) => row && typeof row.title === 'string')
      .map((row, index) => ({
        n: typeof row.n === 'number' ? row.n : index + 1,
        ...(Object.prototype.hasOwnProperty.call(row, 'finding_id')
          ? { finding_id: typeof row.finding_id === 'string' ? row.finding_id : '' }
          : {}),
        rule_id: typeof row.rule_id === 'string' ? row.rule_id : '',
        title: row.title,
        grade: typeof row.grade === 'string' ? row.grade : '',
        parties: Array.isArray(row.parties) ? (row.parties as string[]) : [],
        fact: typeof row.fact === 'string' ? row.fact : '',
      })),
    model: typeof source.model === 'string' ? source.model : null,
    latency_ms: typeof source.latency_ms === 'number' ? source.latency_ms : 0,
    dropped: typeof source.dropped === 'number' ? source.dropped : 0,
  }
}

async function analysisOf(projectId: string, run: Run, bidders: Bidder[]): Promise<AnalysisResult> {
  const [findings, excluded, documents] = await Promise.all([finishedFindings(run.id), excludedOf(run.id), documentsOf(projectId)])
  const clues = resolveBidderIds(cluesOf(findings), bidders)
  const coverageRows = Array.isArray(run.summary?.coverage) ? (run.summary.coverage as CoverageItem[]) : null
  const missing = missingOf(projectId, documents, coverageRows)
  const synthesis = synthesisOf(run.summary?.judgement)
  // 关联组按模型给出的项目级研判（建议书里的关联组与引用线索）归并；没有研判时退回按投标人组合聚组
  const groups = synthesisGroups(clues, bidders, synthesis) ?? buildGroups(clues, bidders)
  const graph = buildGraph(groups, bidders)
  const rating = run.summary?.rating
  const engineGrade = typeof rating === 'string' && isRiskGrade(rating) ? rating : null
  // 项目风险等级以引擎按判定表评出来的为准：一条线索再硬，也代表不了整个项目。
  // 早期的运行没有记评级，才退回按关联组里最高的那个
  const grade: RiskGrade = engineGrade ?? topGradeOf(groups.map((group) => group.grade)) ?? '未发现异常'
  const reason = typeof run.summary?.rating_reason === 'string' ? run.summary.rating_reason : ''
  const gap = missing.length ? `还缺${missing.map((item) => item.label).join('、')}，${missing.map((item) => item.unlocks).join('；')}。` : ''
  const fallback = reason
    ? `${reason}${gap}`
    : groups.length
      ? `发现 ${groups.length} 个关联组。${gap}`
      : clues.length
        ? `命中 ${clues.length} 条线索，还没有聚成关联组。${gap}`
        : `已查范围内没有发现围标串标线索。${gap}`
  return {
    project_id: projectId,
    run_id: run.id,
    started_at: run.started_at ?? run.created_at,
    finished_at: run.finished_at ?? new Date().toISOString(),
    grade,
    conclusion: synthesis?.headline || fallback,
    rating_reason: reason,
    scope: scopeOf(run.summary?.scope),
    groups,
    categories: coverageOf(clues, coverageRows, missing),
    missing,
    graph,
    timeline: timelineOf(clues, groups, coverageRows, bidders.length),
    excluded_count: excluded.length,
    excluded_notes: [...new Set(excluded.map((item) => item.excluded_reason ?? item.title).filter(Boolean))].slice(0, 4),
    judgement: judgementOf(clues),
    synthesis,
  }
}

/* ---------------------------------- 数据源 ---------------------------------- */

export const liveSource: Pick<
  DataSource,
  | 'listProjects'
  | 'getProject'
  | 'getMaterials'
  | 'getAnalysis'
  | 'getProgress'
  | 'listRuns'
  | 'startAnalysis'
  | 'reviewGroup'
  | 'getReport'
  | 'exportReport'
  | 'getTenderCheck'
  | 'runTenderCheck'
> = {
  async listProjects(): Promise<ProjectCard[]> {
    const page = await projectsApi.list('', 1, 100)
    // 种子数据里的内置项目不进列表：产品里只有真实项目与夹具项目两类
    const real = (page.items ?? []).filter((project) => !project.is_sample)
    const cards = await Promise.all(real.map((project) => projectCardOf(project).catch(() => null)))
    return cards.filter((card): card is ProjectCard => Boolean(card))
  },

  async getProject(id): Promise<ProjectDetail> {
    const [project, runs, members] = await Promise.all([projectsApi.get(id), runsApi.list(id), ownerOf(id)])
    const run = latestFinishedMid(runs)
    const bidders = await biddersOf(id)
    const clues = run ? resolveBidderIds(cluesOf(await finishedFindings(run.id).catch(() => [] as Finding[])), bidders) : []
    const groups = buildGroups(clues, bidders)
    const pending = groups.filter((group) => group.review.verdict === 'pending').length
    return {
      id: project.id,
      name: project.name,
      industry: (project.industry ?? null) as unknown as IndustryKey,
      industry_name: project.industry_name ?? null,
      procurement_mode: project.procurement_mode ?? '未填写',
      group: project.group_name || '未分组',
      owner: members.owner || '未指定',
      bidder_count: project.bidder_count,
      document_count: project.document_count,
      status: statusOf(runs, project.stage, pending),
      grade: gradeWithGroups(runs, groups),
      group_count: groups.length,
      clue_count: clues.length,
      hardest_evidence: groups[0]?.hardest.text ?? null,
      analysis_count: midRuns(runs).length,
      last_analysis_at: run?.started_at ?? null,
      created_at: project.created_at,
      source: 'live',
      pack: 'baseline',
      jurisdiction: project.jurisdiction ?? null,
      archived_at: project.archived_at ?? null,
      model_judgement_enabled: (project as unknown as { model_judgement_enabled?: boolean }).model_judgement_enabled !== false,
      reviewed_group_count: groups.filter((group) => group.review.verdict !== 'pending').length,
      can_review: useAuth().has('finding.review'),
    }
  },

  async getMaterials(projectId): Promise<MaterialBoard> {
    const [documents, bidders] = await Promise.all([documentsOf(projectId), biddersOf(projectId)])
    const byRole = (role: MaterialRole) => documents.filter((item) => item.role === role)
    const bidderBoard = bidders.map((bidder) => {
      const own = documents.filter((item) => item.bidder_id === bidder.id && item.role === 'bid')
      return {
        id: bidder.id,
        name: bidder.name,
        document_count: own.length,
        ready: own.some((item) => item.parse_status === 'parsed'),
      }
    })
    return {
      project_id: projectId,
      sections: ROLE_META.map(({ role, label, purpose }) => ({
        role,
        label,
        purpose,
        items: byRole(role).map(materialItemOf),
      })),
      bidders: bidderBoard,
      missing: missingOf(projectId, documents, null),
      ready: bidderBoard.filter((bidder) => bidder.ready).length >= 2,
    }
  },

  async getAnalysis(projectId, runId): Promise<AnalysisResult | null> {
    const runs = await runsApi.list(projectId)
    const run = runId ? midRuns(runs).find((item) => item.id === runId && item.status === 'succeeded') : latestFinishedMid(runs)
    if (!run) return null
    return analysisOf(projectId, run, await biddersOf(projectId))
  },

  async getProgress(projectId): Promise<RunningAnalysis | null> {
    const runs = await runsApi.list(projectId)
    const run = midRuns(runs).find((item) => item.status === 'queued' || item.status === 'running')
    if (!run) return null
    const [steps, projectName] = await Promise.all([runSteps(run.id).catch(() => [] as RunStep[]), projectNameOf(projectId)])
    const doneCount = steps.filter((item) => item.status === 'done').length
    const step = run.status === 'queued' ? 1 : Math.min(ANALYSIS_STEPS.length, doneCount + 1)
    const startedAt = run.started_at ?? run.created_at
    return {
      run_id: run.id,
      project_id: projectId,
      project_name: projectName,
      step,
      step_count: ANALYSIS_STEPS.length,
      step_name: ANALYSIS_STEPS[step - 1] ?? '',
      elapsed_seconds: Math.max(0, Math.floor((Date.now() - new Date(startedAt).getTime()) / 1000)),
      started_at: startedAt,
      steps: ANALYSIS_STEPS.map((name, index) => ({
        name,
        status: index + 1 < step ? 'done' : index + 1 === step ? 'running' : 'waiting',
        note: index + 1 < step ? (steps[index]?.name ?? '') : '',
      })),
      graph: null,
      timeline: [],
    }
  },

  async listRuns(projectId): Promise<AnalysisRun[]> {
    const runs = await runsApi.list(projectId)
    const live = (run: Run) => run.status === 'queued' || run.status === 'running'
    // 标前这一次的结论用招标文件分析自己的三档；不在三档里的不显示等级
    const tenderGradeOf = (run: Run): TenderGrade | null =>
      typeof run.summary?.rating === 'string' && (TENDER_GRADES as readonly string[]).includes(run.summary.rating)
        ? (run.summary.rating as TenderGrade)
        : null
    return Promise.all(
      runs.map(async (run) => {
        const pre = run.stage === 'pre'
        return {
          id: run.id,
          started_at: run.started_at ?? run.created_at,
          finished_at: run.finished_at,
          status: run.status === 'succeeded' ? ('finished' as const) : live(run) ? ('running' as const) : ('failed' as const),
          grade: pre ? tenderGradeOf(run) : projectGradeOf([run]),
          // 线索数直接用运行记录里的 finding_count，不再为每一行再拉一次全部线索
          finding_count: run.status === 'succeeded' ? (run.finding_count ?? 0) : 0,
          // 关联组数（图谱连通分量）与上面并行取，避免逐条串行
          group_count: run.status === 'succeeded' && !pre ? await groupCountOf(run.id).catch(() => 0) : 0,
          step: ANALYSIS_STEPS.length,
          step_count: ANALYSIS_STEPS.length,
          step_name: run.status === 'succeeded' ? '已完成' : live(run) ? '进行中' : '未完成',
          stage: pre ? ('pre' as const) : ('mid' as const),
          mode: run.mode,
        }
      }),
    )
  },

  async startAnalysis(projectId): Promise<void> {
    await runsApi.start(projectId, 'mid')
  },

  async reviewGroup(projectId, groupId, input: ReviewInput): Promise<RelationGroup> {
    const runs = await runsApi.list(projectId)
    const run = latestFinishedMid(runs)
    if (!run) throw new Error('还没有完成过的分析')
    const bidders = await biddersOf(projectId)
    const group = buildGroups(resolveBidderIds(cluesOf(await finishedFindings(run.id)), bidders), bidders).find((item) => item.id === groupId)
    if (!group) throw new Error('没有这个关联组')
    const targets = input.clue_ids?.length ? group.clues.filter((clue) => input.clue_ids?.includes(clue.id)) : group.clues
    const note =
      input.note.trim() ||
      (input.verdict === 'excluded'
        ? '排除：有合理解释，不计入结论'
        : input.verdict === 'to_verify'
          ? `${PENDING_NOTE}证据还不够，按“下一步核实什么”去补`
          : '确认：证据成立，写进风险分析报告')
    const action = input.verdict === 'excluded' ? 'reject' : 'accept'
    for (const clue of targets) {
      await findingsApi.review(clue.id, action, input.verdict === 'to_verify' ? `${PENDING_NOTE}${note.replace(PENDING_NOTE, '')}` : note)
    }
    const fresh = resolveBidderIds(cluesOf(await refreshRun(run.id)), bidders)
    const updated = buildGroups(fresh, bidders).find((item) => item.id === groupId)
    if (!updated) throw new Error('复核后没有取到这个关联组')
    return updated
  },

  async getReport(projectId, runId): Promise<AnalysisReport> {
    const [project, runs, members, bidders, documents] = await Promise.all([
      projectsApi.get(projectId),
      runsApi.list(projectId),
      ownerOf(projectId),
      biddersOf(projectId),
      documentsOf(projectId),
    ])
    const run = runId ? midRuns(runs).find((item) => item.id === runId && item.status === 'succeeded') : latestFinishedMid(runs)
    if (!run) throw new Error('还没有完成过的分析')
    // 正式 JSON 提供成稿字段；完整分析提供关联组、图谱、覆盖、排除数与复核状态，两者都不可省。
    const reportJson = await api<Record<string, any>>(`/runs/${run.id}/report?format=json`).catch(() => null)
    const result = await analysisOf(projectId, run, bidders)
    const clues = result.groups.flatMap((group) => group.clues)
    const reviews = clues
      .flatMap((clue) => clue.review.history)
      .sort((a, b) => b.at.localeCompare(a.at))
    const analysed = result.categories.filter((item) => item.status === 'analysed').length
    const bidderCount = project.bidder_count || bidders.length

    /* ---- 正式报告版面的完整数据 ---- */
    const rawClues: Array<Record<string, any>> = Array.isArray(reportJson?.['线索']) ? (reportJson!['线索'] as Array<Record<string, any>>) : []
    const clueById = new Map(clues.map((clue) => [clue.id, clue]))
    const clueByRuleTitle = new Map<string, Clue | null>()
    const clueKey = (ruleId: string, title: string) => `${ruleId}|${title.replace(/\s+/g, ' ').trim()}`
    for (const clue of clues) {
      const key = clueKey(clue.rule_id, clue.title)
      clueByRuleTitle.set(key, clueByRuleTitle.has(key) ? null : clue)
    }
    const reportClues = (rawClues.length ? rawClues : (clues as unknown as Array<Record<string, any>>)).map((raw, index): ReportClue => {
      if (typeof raw['编号'] === 'string' && typeof raw['标题'] === 'string') {
        const hasFindingId = Object.prototype.hasOwnProperty.call(raw, 'finding_id')
        const rawFindingId = typeof raw['finding_id'] === 'string' ? raw['finding_id'] : ''
        const matched = hasFindingId
          ? (clueById.get(rawFindingId) ?? null)
          : (clueByRuleTitle.get(clueKey(raw['编号'], raw['标题'])) ?? null)
        const reportId = matched?.id ?? (rawFindingId || `r-${index}`)
        const evidence = (Array.isArray(raw['证据']) ? raw['证据'] : []).map((item: Record<string, any>, i: number) => ({
          id: `${reportId}-r${i}`,
          bidder_name: (item['bidder_name'] as string | null) ?? null,
          file_name: (item['file_name'] as string) ?? '材料',
          page_no: Number(item['page_no'] ?? 0),
          quote: (item['quote'] as string) ?? '',
        }))
        return {
          id: reportId,
          rule_id: raw['编号'],
          category: matched?.category ?? ((raw['编号'].split('-')[0] || 'B1') as CategoryKey),
          category_name: (raw['特征'] as string) || matched?.category || '',
          title: raw['标题'],
          grade: (raw['等级'] as RiskGrade) ?? matched?.grade ?? '暂无法评级',
          fact: (raw['事实'] as string) || matched?.fact || '',
          reason: (raw['判断理由'] as string) || matched?.reason || '',
          other_explanations: (raw['其他合理解释'] as string) || matched?.other_explanations || '',
          suggestion: (raw['修改建议'] as string) || matched?.suggestion || '',
          basis: (raw['依据'] as string) || matched?.basis || '',
          model_opinion: matched?.model_opinion ?? null,
          model_reason: matched?.model_reason ?? null,
          model_confidence: matched?.model_confidence ?? null,
          fusion_decision: matched?.fusion_decision ?? null,
          review_status: matched?.review.verdict ?? (raw['复核'] === '已采纳' ? 'confirmed' : raw['复核'] === '已驳回' ? 'excluded' : 'pending'),
          review_note: (raw['复核意见'] as string) || matched?.review.note || '',
          evidence: evidence.length ? evidence : (matched?.evidence ?? []).map((item) => ({
            id: item.id, bidder_name: item.bidder_name, file_name: item.file_name, page_no: item.page_no, quote: item.quote,
          })),
        }
      }
      const clue = raw as unknown as Clue
      return {
        id: clue.id,
        rule_id: clue.rule_id,
        category: clue.category,
        category_name: CATEGORY_NAME[clue.category] ?? clue.category,
        title: clue.title,
        grade: clue.grade,
        fact: clue.fact,
        reason: clue.reason ?? clue.fact,
        other_explanations: clue.other_explanations ?? '',
        suggestion: clue.suggestion ?? clue.next_step,
        basis: clue.basis ?? '',
        model_opinion: clue.model_opinion,
        model_reason: clue.model_reason,
        model_confidence: clue.model_confidence ?? null,
        fusion_decision: clue.fusion_decision ?? null,
        review_status: clue.review.verdict,
        review_note: clue.review.note,
        evidence: clue.evidence.map((item) => ({ id: item.id, bidder_name: item.bidder_name, file_name: item.file_name, page_no: item.page_no, quote: item.quote })),
      }
    })

    const gradeCounts: Partial<Record<RiskGrade, number>> = {}
    for (const clue of reportClues) gradeCounts[clue.grade] = (gradeCounts[clue.grade] ?? 0) + 1

    const categorySource: Array<Record<string, any>> = Array.isArray(reportJson?.['问题大类']?.['行'])
      ? (reportJson!['问题大类']['行'] as Array<Record<string, any>>)
      : []
    const categoryRows = categorySource.length
      ? categorySource.map((row) => ({
          name: String(row['问题大类'] ?? ''),
          count: Number(row['线索数'] ?? 0),
          top_grade: String(row['最高等级'] ?? ''),
          share: String(row['占比'] ?? ''),
          rules: String(row['涉及规则'] ?? ''),
        }))
      : [...new Set(reportClues.map((clue) => clue.category_name))].map((name) => {
          const members = reportClues.filter((clue) => clue.category_name === name)
          return {
            name,
            count: members.length,
            top_grade: members.map((clue) => clue.grade).sort((a, b) => GRADES.indexOf(a) - GRADES.indexOf(b))[0] ?? '',
            share: `${Math.round((members.length / Math.max(1, reportClues.length)) * 100)}%`,
            rules: members.map((clue) => clue.rule_id).filter(Boolean).join('、'),
          }
        })

    const bidderCounts = bidders
      .map((bidder) => ({
        name: bidder.name,
        count: reportClues.filter((clue) => clue.evidence.some((e) => e.bidder_name === bidder.name) || clue.title.includes(bidder.name)).length,
      }))
      .filter((item) => item.count > 0)
      .sort((a, b) => b.count - a.count)

    const relation = reportJson?.['关联关系'] as Record<string, any> | undefined
    const reviewRecords: Array<Record<string, string>> = Array.isArray(reportJson?.['复核记录']) ? (reportJson!['复核记录'] as Array<Record<string, string>>) : []
    const appendixRaw = (reportJson?.['附录'] ?? {}) as Record<string, any>
    const processRaw: Array<Record<string, any>> = Array.isArray(reportJson?.['分析过程']) ? (reportJson!['分析过程'] as Array<Record<string, any>>) : []
    const coverRaw = (reportJson?.['封面'] ?? {}) as Record<string, string>
    const ratingHeadline = result ? result.synthesis?.headline || result.rating_reason || result.conclusion : String(reportJson?.['汇总']?.['judgement']?.['headline'] || reportJson?.['汇总']?.['rating_reason'] || '')

    return {
      project: {
        id: project.id,
        name: project.name,
        industry: (project.industry ?? null) as unknown as IndustryKey,
        procurement_mode: project.procurement_mode ?? '未填写',
      },
      run_id: run.id,
      generated_at: run.finished_at ?? new Date().toISOString(),
      grade: (typeof reportJson?.['汇总']?.['rating'] === 'string' ? (reportJson['汇总']['rating'] as RiskGrade) : result?.grade) ?? '未发现异常',
      rating_headline: ratingHeadline,
      rating_reason: String(reportJson?.['汇总']?.['rating_reason'] ?? result?.rating_reason ?? ''),
      judgement: result ? (result.synthesis ?? null) : synthesisOf(reportJson?.['汇总']?.['judgement']) ?? null,
      clues: reportClues,
      category_rows: categoryRows,
      bidder_counts: bidderCounts,
      relation_columns: Array.isArray(relation?.['列']) ? (relation!['列'] as string[]) : [],
      relation_rows: Array.isArray(relation?.['行']) ? (relation!['行'] as Array<Record<string, string>>) : [],
      relation_note: typeof relation?.['说明'] === 'string' ? (relation['说明'] as string) : '',
      review_records: reviewRecords,
      appendix: {
        evidence_index: Array.isArray(appendixRaw['证据索引']) ? (appendixRaw['证据索引'] as Array<Record<string, string>>) : [],
        rules_version: typeof appendixRaw['规则版本'] === 'string' ? appendixRaw['规则版本'] : '',
        law_versions: Array.isArray(appendixRaw['法规版本']) ? (appendixRaw['法规版本'] as string[]) : [],
      },
      process: processRaw.map((row) => ({ name: String(row['步骤'] ?? ''), status: String(row['状态'] ?? ''), summary: '' })),
      cover: {
        stage: coverRaw['分析阶段'] || (run.stage === 'pre' ? '招标文件分析' : '投标文件分析'),
        procurement_mode: project.procurement_mode ?? '未填写',
        compiler: coverRaw['编制人'] || '系统自动生成',
        reviewer: coverRaw['复核人'] || '尚未复核',
        date: coverRaw['报告日期'] || new Date(run.finished_at ?? run.created_at).toISOString().slice(0, 10),
        materials: `${project.document_count || documents.length} 份材料 · 投标文件 ${documents.filter((item) => item.role === 'bid').length} 份`,
      },
      grade_counts: gradeCounts,
      summary: {
        bidder_count: bidderCount,
        document_count: project.document_count || documents.length,
        group_count: result.groups.length,
        clue_count: reportClues.length || clues.length,
        excluded_count: result?.excluded_count ?? 0,
        analysed,
        paragraphs: result
          ? [
              result.conclusion,
              `共比对 ${bidderCount} 家投标人的 ${documents.filter((item) => item.role === 'bid').length} 份投标文件，八项特征里分析了 ${analysed} 类，命中 ${clues.length} 条线索，聚成 ${result.groups.length} 个关联组。`,
              result.excluded_count
                ? `另有 ${result.excluded_count} 处相似经判断属于公共素材、统一模板或照录招标文件，不计入。`
                : '',
              reviews.length
                ? `复核：${[...new Set(reviews.map((review) => review.reviewer))].join('、')}复核了 ${result.groups.filter((group) => group.review.verdict !== 'pending').length} 个关联组，其中确认 ${result.groups.filter((group) => group.review.verdict === 'confirmed').length} 个、排除 ${result.groups.filter((group) => group.review.verdict === 'excluded').length} 个、记为待核 ${result.groups.filter((group) => group.review.verdict === 'to_verify').length} 个。`
                : '关联组还没有复核。',
            ].filter(Boolean)
          : [ratingHeadline],
      },
      issues: (result?.groups ?? []).map((group) => ({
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
      graph: result?.graph ?? { nodes: [], edges: [] },
      unanalysed: result
        ? result.categories
            .filter((item) => item.status === 'unanalysed')
            .map((item) => ({ category: item.key, reason: `缺${item.missing ?? '数据'}。${item.how ?? ''}` }))
        : (Array.isArray(reportJson?.['汇总']?.['coverage']) ? (reportJson!['汇总']['coverage'] as Array<Record<string, any>>) : [])
            .filter((row) => row['status'] !== '已核')
            .map((row) => ({ category: String(row['category'] ?? 'B1') as CategoryKey, reason: String(row['missing'] || '缺少对照材料') })),
      record: {
        operator: members.owner || '—',
        reviewer: reviews[0]?.reviewer ?? members.reviewer ?? null,
        date: reviews[0]?.at ?? run.finished_at,
      },
      reviews,
    }
  },

  async exportReport(projectId, runId, format): Promise<void> {
    let id = runId
    if (!id) {
      const runs = await runsApi.list(projectId)
      id = latestFinishedMid(runs)?.id
    }
    if (!id) throw new Error('还没有完成过的分析')
    const expected = {
      docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      pdf: 'application/pdf',
    }[format]
    let response: Response
    try {
      response = await fetch(runsApi.reportUrl(id, format), { headers: { Accept: expected } })
    } catch {
      throw offlineError('报告导出')
    }
    if (!response.ok) {
      const error = await parseError(response)
      if (response.status === 401 && error.code === 'AUTH_REQUIRED') notifyUnauthorized()
      throw error
    }
    const contentType = (response.headers.get('Content-Type') ?? '').split(';')[0]!.trim().toLowerCase()
    if (contentType !== expected) {
      throw new ApiError('REPORT_CONTENT_TYPE', `导出失败：服务返回的内容类型是 ${contentType || '未知'}，不是 ${expected}`, response.status)
    }
    const blob = await response.blob()
    if (!blob.size) throw new ApiError('REPORT_EMPTY', '导出失败：服务返回了空文件，请稍后重试', response.status, null, true)

    const disposition = response.headers.get('Content-Disposition') ?? ''
    const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
    let fileName = `风险分析报告.${format}`
    if (encodedName) {
      try {
        fileName = decodeURIComponent(encodedName)
      } catch {
        // 文件名非法不影响已校验的报告内容，使用上面的稳定名称。
      }
    }
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = fileName.replace(/[\\/:*?"<>|]/g, '')
    anchor.rel = 'noopener'
    document.body.append(anchor)
    anchor.click()
    anchor.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 4000)
  },

  async getTenderCheck(projectId, runId): Promise<TenderCheckResult> {
    const runs = await runsApi.list(projectId)
    const pre = preRuns(runs)
    // 指定了某一次就看那一次；没有指定时取最近一次完成的
    const active = pre.find((item) => item.status === 'queued' || item.status === 'running')
    if (active && !runId) return { status: 'running', checked_at: null, requirement_count: 0, issues: [] }
    const run = runId ? pre.find((item) => item.id === runId && item.status === 'succeeded') : pre.find((item) => item.status === 'succeeded')
    if (!run) return { status: 'never', checked_at: null, requirement_count: 0, issues: [] }
    const [requirements, findings] = await Promise.all([requirementCountOf(projectId), finishedFindings(run.id)])
    // “提取的要求”优先用要求清单的条数；要求清单还没跑过时，用这次分析实际查过的条款数（summary.units），
    // 不拿 0 冒充“一条要求都没提取到”。
    const units = Number(run.summary?.units ?? 0)
    const clauses = Number(run.summary?.candidates ?? 0)
    const raw = findings.filter((item) => TENDER_KEYS.has(item.category))
    const clues = cluesOf(raw, TENDER_KEYS)
    // 招标文件分析的线索等级用它自己的三档（重点关注、疑似风险），不换成标中的五档
    const tenderGradeOf = (item: Finding): TenderGrade => (['重点关注', '疑似风险'].includes(item.grade) ? item.grade : '疑似风险') as TenderGrade
    raw.forEach((item, index) => {
      const clue = clues[index]
      if (!clue) return
      clue.grade = tenderGradeOf(item) as unknown as RiskGrade
      clue.rule_grade = tenderGradeOf(item) as unknown as RiskGrade
    })
    const synthesis = synthesisOf(run.summary?.judgement)
    const rating = run.summary?.rating
    const grade: TenderGrade | null =
      typeof rating === 'string' && (TENDER_GRADES as readonly string[]).includes(rating) ? (rating as TenderGrade) : null
    const ratingReason = typeof run.summary?.rating_reason === 'string' ? run.summary.rating_reason : ''
    return {
      status: 'done',
      checked_at: run.finished_at,
      requirement_count: requirements || units || clauses,
      run_id: run.id,
      grade,
      conclusion:
        synthesis?.headline ||
        ratingReason ||
        (raw.length ? `已查 ${units || clauses} 条条款，命中 ${raw.length} 条线索。` : '已查条款中没有发现排他性线索。'),
      rating_reason: ratingReason,
      synthesis,
      judgement: judgementOf(clues),
      issues: raw.map(
        (item, index): TenderIssue => ({
          id: item.id,
          category: item.category as TenderIssue['category'],
          title: item.title,
          grade: tenderGradeOf(item),
          quote: item.fact || item.evidence[0]?.quote || item.title,
          page_no: Math.max(0, ...item.evidence.map((evidence) => evidence.page_no)),
          // 第一个带文件名的证据决定“点开原文”打开哪份招标文件、哪一页
          document_id: item.evidence.find((evidence) => evidence.document_id)?.document_id ?? null,
          file_name: item.evidence.find((evidence) => evidence.file_name)?.file_name ?? null,
          suggestion: item.suggestion,
          basis: item.basis,
          clue: clues[index],
        }),
      ),
    }
  },

  async runTenderCheck(projectId): Promise<TenderCheckResult> {
    const extract = await requirementsApi.extract(projectId).catch((error) => {
      // 要求提取过一次后再提取，接口会拒绝：不算失败，接着跑分析
      if (!(error instanceof Error)) throw error
      return { count: -1 }
    })
    dropMemo(`req:${projectId}`)
    await runsApi.start(projectId, 'pre')
    return { status: 'running', checked_at: null, requirement_count: Math.max(0, extract.count), issues: [] }
  },
}
