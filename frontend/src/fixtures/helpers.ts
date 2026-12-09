/**
 * 夹具的构造工具。证据编号按项目内出现顺序自动排，写数据的人只管内容。
 */
import { gradeRank, gradeWeight } from '@/lib/grades'
import type { PackKey } from '@/lib/types/library'
import type {
  Clue,
  ClueWeight,
  Evidence,
  EvidencePage,
  MaterialItem,
  MaterialRole,
  MissingData,
  ModelOpinion,
  ProjectCard,
  RelationGraph,
  RelationGroup,
  ReviewState,
  ReviewVerdict,
  RiskGrade,
} from '@/lib/types/analysis'

/** 证据所属的材料 */
export interface DocRef {
  id: string
  file_name: string
  bidder_id: string | null
  bidder_name: string | null
}

/** 开标记录导出表的全部内容，平台类证据共用这一张 */
export interface PlatformTable {
  columns: string[]
  rows: string[][]
}

export const pendingReview = (): ReviewState => ({ verdict: 'pending', note: '', reviewer: null, reviewed_at: null, history: [] })

export const reviewed = (verdict: ReviewVerdict, note: string, reviewer: string, at: string): ReviewState => ({
  verdict,
  note,
  reviewer,
  reviewed_at: at,
  history: [{ id: `r-${at}`, verdict, note, reviewer, at }],
})

export class EvidenceBuilder {
  private n = 0

  private next(): string {
    this.n += 1
    return `E-${String(this.n).padStart(2, '0')}`
  }

  /** 正文里的一段：给前后各一两行，原文对照画出一页并把这一段高亮 */
  text(doc: DocRef, page_no: number, quote: string, ctx: { heading: string; before?: string[]; after?: string[] }): Evidence {
    const lines = [...(ctx.before ?? []), quote, ...(ctx.after ?? [])]
    const page: EvidencePage = { kind: 'text', heading: ctx.heading, lines, quote_index: ctx.before?.length ?? 0 }
    return {
      id: this.next(),
      kind: 'text',
      document_id: doc.id,
      file_name: doc.file_name,
      bidder_id: doc.bidder_id,
      bidder_name: doc.bidder_name,
      page_no,
      locator: `第 ${page_no} 页`,
      quote,
      bbox: null,
      page,
    }
  }

  /** 文档属性里的几个字段 */
  meta(doc: DocRef, rows: Array<[string, string]>, highlight: string[]): Evidence {
    const values = rows.filter(([name]) => highlight.includes(name)).map(([, value]) => value)
    const page: EvidencePage = { kind: 'meta', rows, highlight }
    return {
      id: this.next(),
      kind: 'meta',
      document_id: doc.id,
      file_name: doc.file_name,
      bidder_id: doc.bidder_id,
      bidder_name: doc.bidder_name,
      page_no: 0,
      locator: '文档属性',
      quote: highlight.map((name, index) => `${name}：${values[index] ?? ''}`).join('；'),
      bbox: null,
      page,
    }
  }

  /** 开标记录里的几个单元格。cells 是 [行, 列]，从 0 数 */
  platform(doc: DocRef, table: PlatformTable, locator: string, quote: string, cells: Array<[number, number]>): Evidence {
    const page: EvidencePage = { kind: 'platform', columns: table.columns, rows: table.rows, highlight_cells: cells }
    return {
      id: this.next(),
      kind: 'platform',
      document_id: doc.id,
      file_name: doc.file_name,
      bidder_id: doc.bidder_id,
      bidder_name: doc.bidder_name,
      page_no: 0,
      locator,
      quote,
      bbox: null,
      page,
    }
  }
}

export interface ClueSpec {
  rule_id: string
  category: Clue['category']
  title: string
  evidence: Evidence[]
  fact: string
  inference: string
  next_step: string
  /** 规则给出的等级；不给就按重点核查 */
  rule_grade?: RiskGrade
  /** 模型意见；null 表示这条没有送模型 */
  model?: { opinion: ModelOpinion; reason: string } | null
  /** 最终等级；不给就等于规则等级。强规则命中、模型反对时只降一级 */
  grade?: RiskGrade
  weight?: ClueWeight
  review?: ReviewState
}

const WEIGHT_BY_GRADE: Record<RiskGrade, ClueWeight> = {
  重点核查: 'strong',
  疑似异常: 'strong',
  一般关注: 'weak',
  暂无法评级: 'weak',
  未发现异常: 'weak',
}

export function clue(spec: ClueSpec): Clue {
  const rule_grade = spec.rule_grade ?? '重点核查'
  const grade = spec.grade ?? rule_grade
  return {
    id: `${spec.rule_id}-${spec.evidence[0]?.id ?? ''}`.toLowerCase(),
    rule_id: spec.rule_id,
    category: spec.category,
    title: spec.title,
    grade,
    rule_grade,
    model_opinion: spec.model?.opinion ?? null,
    model_reason: spec.model?.reason ?? null,
    weight: spec.weight ?? WEIGHT_BY_GRADE[grade],
    evidence: spec.evidence,
    fact: spec.fact,
    inference: spec.inference,
    next_step: spec.next_step,
    review: spec.review ?? pendingReview(),
  }
}

/** 法定情形的线索分量记 statutory */
export const statutoryClue = (spec: ClueSpec): Clue => ({ ...clue(spec), weight: spec.grade === '一般关注' ? 'weak' : 'statutory' })

export interface GroupSpec {
  id: string
  bidder_ids: string[]
  bidder_names: string[]
  grade: RiskGrade
  statutory: boolean
  clues: Clue[]
  conclusion: string
  /** 最硬的一条证据，一句话；不给就取分量最重那条线索的标题 */
  hardest_text?: string
  missing?: MissingData[]
  review?: ReviewState
}

const SUBJECT: Clue['category'][] = ['B2', 'B6']

export function group(spec: GroupSpec): RelationGroup {
  const categories = new Set(spec.clues.map((item) => item.category))
  const strongest = [...spec.clues].sort((a, b) => {
    const rank = (x: Clue) => (x.weight === 'statutory' ? 0 : x.weight === 'strong' ? 1 : 2)
    return rank(a) - rank(b)
  })[0]
  const evidence = strongest?.evidence[0]
  return {
    id: spec.id,
    bidder_ids: spec.bidder_ids,
    bidder_names: spec.bidder_names,
    grade: spec.grade,
    subject_categories: [...categories].filter((key) => SUBJECT.includes(key)).length,
    behavior_categories: [...categories].filter((key) => !SUBJECT.includes(key)).length,
    statutory: spec.statutory,
    hardest: { clue_id: strongest?.id ?? '', evidence_id: evidence?.id ?? '', text: spec.hardest_text ?? strongest?.title ?? '' },
    clue_count: spec.clues.length,
    clues: spec.clues,
    conclusion: spec.conclusion,
    missing: spec.missing ?? [],
    review: spec.review ?? pendingReview(),
  }
}

/**
 * 一条边：把 source 与 target 之间的若干条线索汇总成一条。
 * 同一对节点、同一类特征只出一条边，边上标出线索数与证据编号。
 */
export function link(
  source: string,
  target: string,
  category: Clue['category'],
  clues: Clue[],
): RelationGraph['edges'][number] {
  const grade = [...clues].sort((a, b) => gradeRank(a.grade) - gradeRank(b.grade))[0]?.grade ?? '一般关注'
  return {
    id: `${source}-${target}-${category}`,
    source,
    target,
    clue_ids: clues.map((item) => item.id),
    evidence_ids: [...new Set(clues.flatMap((item) => item.evidence.map((evidence) => evidence.id)))],
    category,
    count: clues.length,
    weight: gradeWeight(grade),
    grade,
  }
}

export interface MaterialSpec {
  id: string
  role: MaterialRole
  title: string
  file_name: string
  bidder_id: string | null
  bidder_name: string | null
  page_count: number
  /** 字节 */
  size: number
  parse_status?: MaterialItem['parse_status']
}

export const material = (spec: MaterialSpec, uploaded_at: string): MaterialItem => ({
  id: spec.id,
  role: spec.role,
  title: spec.title,
  file_name: spec.file_name,
  bidder_id: spec.bidder_id,
  bidder_name: spec.bidder_name,
  page_count: spec.page_count,
  size: spec.size,
  parse_status: spec.parse_status ?? 'parsed',
  version: 1,
  uploaded_at,
})

export const mb = (n: number): number => Math.round(n * 1024 * 1024)

/** 一个项目夹具的骨架字段 */
export interface ProjectBase {
  card: Omit<ProjectCard, 'source'>
  /** 按哪个行业包分析 */
  pack: PackKey
  /** 已复核的关联组数 */
  reviewed_group_count: number
  can_review: boolean
}
