/**
 * 围标串标风险分析的数据契约。页面只认这里的类型，不直接碰接口返回的原始结构。
 * 用词按《产品用语表》：分析、复核、线索、关联组、风险等级、线索等级、未分析、投标人、风险分析报告。
 */
import type { AnalysisStage } from '@/lib/traits'

export type { AnalysisStage }

/* ---------------------------------- 风险等级 ---------------------------------- */

/** 项目的风险等级与线索等级共用这五个取值。null 表示还没有分析过。 */
export type RiskGrade = '重点核查' | '疑似异常' | '一般关注' | '暂无法评级' | '未发现异常'

/** 等级从重到轻的顺序，列表排序与图例都按它 */
export const GRADES: readonly RiskGrade[] = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']

/* ---------------------------------- 八项特征 ---------------------------------- */

/** 投标文件分析的八项特征。编号沿用规则包：B9 空缺，保证金同源是 B10。 */
export type CategoryKey = 'B1' | 'B2' | 'B3' | 'B4' | 'B10' | 'B6' | 'B5' | 'B7' | 'B8'
/** 招标文件体检的七类情形，单独成组，不进八项分布。编号沿用规则包。 */
export type TenderCategoryKey = 'A1' | 'A2' | 'A3' | 'A4' | 'A5' | 'A6' | 'A7'
export type RuleCategoryKey = CategoryKey | TenderCategoryKey

/** 招标文件体检的结论：与风险分析不是同一把尺子 */
export type TenderGrade = '重点关注' | '疑似风险' | '未发现异常'

/* ---------------------------------- 行业 ---------------------------------- */

export type IndustryKey = 'lighting' | 'it_equipment' | 'property_service' | 'repair_works'

export interface Industry {
  key: IndustryKey
  name: string
  /** 表格里用的短名 */
  short: string
}

/* ---------------------------------- 项目 ---------------------------------- */

/** 项目现在处在哪一步。待复核与待补数据同时存在时，取待复核。 */
export type ProjectStatus = 'preparing' | 'running' | 'reviewing' | 'missing_data' | 'done'

export interface ProjectCard {
  id: string
  name: string
  industry: IndustryKey
  /** 接口给出的行业展示名；没有时按键取 */
  industry_name?: string | null
  procurement_mode: string
  /** 能看这个项目的分组 */
  group: string
  /** 经办人的显示名 */
  owner: string
  bidder_count: number
  document_count: number
  status: ProjectStatus
  grade: RiskGrade | null
  /** 关联组数，不含已排除的 */
  group_count: number
  clue_count: number
  /** 最硬的一条证据，一句话 */
  hardest_evidence: string | null
  analysis_count: number
  last_analysis_at: string | null
  created_at: string
  /** 夹具项目由数据文件提供；真实项目走现有接口 */
  source: 'fixture' | 'live'
}

export interface ProjectDetail extends ProjectCard {
  /** 采购制度：政府采购 / 建设工程 / 通用 */
  jurisdiction?: string | null
  /** 归档时间；有值表示只读 */
  archived_at?: string | null
  /** 按哪个行业包分析 */
  pack: 'baseline' | IndustryKey
  /** 本次分析是否用模型研判；老项目没有这个字段时视为开 */
  model_judgement_enabled?: boolean
  /** 已复核的关联组数 */
  reviewed_group_count: number
  can_review: boolean
}

/* ---------------------------------- 总览 ---------------------------------- */

export type MetricKey = 'projects' | 'analyses' | 'groups' | 'pending_review'

export interface OverviewMetric {
  key: MetricKey
  label: string
  value: number
  /** 这个数怎么算的 */
  how: string
  /** 点了去哪 */
  to: string
}

/** 分析过程的固定七步；进度与“分析中”的呈现都按它 */
export const ANALYSIS_STEPS: readonly string[] = [
  '读取并校验材料',
  '比对文档属性与制作信息',
  '比对正文相似段落，排除公共素材',
  '比对联系方式、人员与账户',
  '核对报价与评分',
  '模型逐条判断线索',
  '聚成关联组并给出风险等级',
]

export interface AnalysisProgressStep {
  name: string
  status: 'done' | 'running' | 'waiting'
  /** 这一步做完后得到什么 */
  note: string
}

export interface RunningAnalysis {
  run_id: string
  project_id: string
  project_name: string
  /** 当前第几步 */
  step: number
  /** 一共几步 */
  step_count: number
  step_name: string
  elapsed_seconds: number
  started_at: string
  steps: AnalysisProgressStep[]
  /** 分析完成后会得到的图谱与时间线，用于边分析边点亮；真实分析在完成前为 null */
  graph: RelationGraph | null
  timeline: AnalysisStep[]
}

export interface TodoItem {
  key: string
  label: string
  value: number
  to: string
}

export interface CategoryHits {
  key: CategoryKey
  hits: number
}

/** 近期出过报告的项目 */
export interface RecentReport {
  project_id: string
  project_name: string
  grade: RiskGrade
  generated_at: string
  operator: string
}

export interface OverviewData {
  metrics: OverviewMetric[]
  running: RunningAnalysis[]
  todo: TodoItem[]
  projects: Array<ProjectCard & { graph: RelationGraph | null }>
  categories: CategoryHits[]
  reports: RecentReport[]
  generated_at: string
}

/* ---------------------------------- 证据与线索 ---------------------------------- */

/** 证据在原件里的三种形态：正文、文档属性、平台导出表的一行 */
export type EvidenceKind = 'text' | 'meta' | 'platform'

/** 夹具证据所在的页面内容。原文对照据此画出页面并把摘录高亮；真实材料走阅读器，不用它。 */
export type EvidencePage =
  | { kind: 'text'; heading: string; lines: string[]; quote_index: number }
  | { kind: 'meta'; rows: Array<[string, string]>; highlight: string[] }
  | { kind: 'platform'; columns: string[]; rows: string[][]; highlight_cells: Array<[number, number]> }

export interface Evidence {
  /** 证据编号，如 E-03 */
  id: string
  kind: EvidenceKind
  document_id: string
  file_name: string
  bidder_id: string | null
  bidder_name: string | null
  /** 0 表示没有页码（文档属性、平台导出表） */
  page_no: number
  /** 给人看的位置：第 12 页、文档属性、开标记录第 5 行 */
  locator: string
  quote: string
  bbox: [number, number, number, number] | null
  page: EvidencePage | null
}

export type ModelOpinion = '支持' | '推翻' | '存疑'

/** 线索在关联组里的分量 */
export type ClueWeight = 'statutory' | 'strong' | 'weak'

export interface Clue {
  id: string
  rule_id: string
  category: CategoryKey
  /** 一句话说清异常 */
  title: string
  /** 线索等级：最终采用的 */
  grade: RiskGrade
  /** 规则给出的等级 */
  rule_grade: RiskGrade
  model_opinion: ModelOpinion | null
  model_reason: string | null
  /** 模型给的置信度（0–1）；没有送模型为 null */
  model_confidence?: number | null
  /** 规则等级与模型意见的融合说明 */
  fusion_decision?: string | null
  /** 规则判断理由 / 其他合理解释 / 核实建议 / 规则依据（原文口径，界面不改写） */
  reason?: string
  other_explanations?: string
  suggestion?: string
  basis?: string
  weight: ClueWeight
  /** 第一问：原文在哪里 */
  evidence: Evidence[]
  /** 第二问的事实部分：规则比对得到的、可复核的内容 */
  fact: string
  /** 第二问的推断部分：意味着什么，有哪些合理的解释 */
  inference: string
  /** 第三问：下一步核实什么 */
  next_step: string
  review: ReviewState
}

/* ---------------------------------- 复核 ---------------------------------- */

export type ReviewVerdict = 'confirmed' | 'excluded' | 'to_verify'
export type ReviewVerdictValue = ReviewVerdict | 'pending'

export interface ReviewLog {
  id: string
  verdict: ReviewVerdict
  note: string
  reviewer: string
  at: string
}

export interface ReviewState {
  verdict: ReviewVerdictValue
  note: string
  reviewer: string | null
  reviewed_at: string | null
  history: ReviewLog[]
}

/* ---------------------------------- 关联组 ---------------------------------- */

export interface MissingData {
  key: string
  label: string
  categories: CategoryKey[]
  /** 补上之后能分析什么 */
  unlocks: string
  /** 怎么补 */
  how: string
  action: { label: string; to: string }
}

export interface RelationGroup {
  id: string
  bidder_ids: string[]
  bidder_names: string[]
  grade: RiskGrade
  /** 主体关联类数 */
  subject_categories: number
  /** 行为类数 */
  behavior_categories: number
  statutory: boolean
  /** 最硬的一条证据 */
  hardest: { clue_id: string; evidence_id: string; text: string }
  clue_count: number
  clues: Clue[]
  /** 综合这一组后的结论 */
  conclusion: string
  missing: MissingData[]
  review: ReviewState
}

/* ---------------------------------- 关系图谱 ---------------------------------- */

/** 节点五类：投标人、人员、电话、报价、历史项目 */
export type GraphNodeKind = 'bidder' | 'person' | 'phone' | 'price' | 'history'

export interface RelationGraphNode {
  id: string
  kind: GraphNodeKind
  label: string
  /** 投标人节点的编号，点节点跳到那家投标人 */
  bidder_id?: string
  grade?: RiskGrade | null
  /** 节点下方的小字：如“报价 486.2 万”“同一编制人” */
  sub?: string
}

export interface RelationGraphEdge {
  id: string
  source: string
  target: string
  /** 这条边汇总了哪些线索 */
  clue_ids: string[]
  /** 边上标出的证据编号 */
  evidence_ids: string[]
  category: CategoryKey
  /** 汇总的线索数 */
  count: number
  /** 1 到 3：线索等级对应的线宽 */
  weight: number
  grade: RiskGrade
}

export interface RelationGraph {
  nodes: RelationGraphNode[]
  edges: RelationGraphEdge[]
}

/* ---------------------------------- 分析结果 ---------------------------------- */

export type CategoryStatus = 'analysed' | 'unanalysed'

export interface CategoryCoverage {
  key: CategoryKey
  status: CategoryStatus
  hits: number
  /** 未分析时：缺什么 */
  missing: string | null
  /** 未分析时：怎么补 */
  how: string | null
}

/** 推理时间线的一步 */
export interface AnalysisStep {
  id: string
  kind: 'hypothesis' | 'evidence' | 'conclusion' | 'missing'
  text: string
  evidence_ids: string[]
}

export interface JudgementCount {
  supported: number
  overruled: number
  doubtful: number
}

/** 项目级智能研判里的一条推理：clues 是展示序号；新运行另带与之一一对应的 Finding.id。 */
export interface JudgementPoint {
  text: string
  clues: number[]
  /** 历史运行没有此字段；此时只能在 clueIndex 唯一匹配后回退，不能按排序位置猜测。 */
  finding_ids?: string[]
}

/** 项目级智能研判：智能体把线索讲成结论。每条推理都标注了依据的线索，找不到依据的推理不采用 */
export interface ProjectJudgement {
  /** true：模型给出了结论；false：没有结论，原因看 reason，已查范围看 points */
  available: boolean
  reason: string
  headline: string
  points: JudgementPoint[]
  groups: Array<{ parties: string[]; chain: string; assessment: string; next: string }>
  next_steps: string[]
  search_suggestions: Array<{ target: string; query: string; why: string }>
  stage: string
  /** 研判时看到的线索清单：序号从 1 起 */
  clueIndex: Array<{ n: number; finding_id?: string; rule_id: string; title: string; grade: string; parties: string[]; fact: string }>
  model: string | null
  latency_ms: number
  /** 模型给了、但找不到线索依据而没有采用的推理条数 */
  dropped: number
}

/** 分析范围：几项已核、哪几项没核 */
export interface AnalysisScope {
  level: 'preliminary' | 'complete'
  analysed: number
  total: number
  analysed_names: string[]
  missing_names: string[]
}

export interface AnalysisResult {
  project_id: string
  run_id: string
  started_at: string
  finished_at: string
  /** 项目风险等级：引擎按判定表评出来的（主体关联、行为线索与证据强度），不取单个关联组的等级 */
  grade: RiskGrade
  /** 一句话结论：有项目级智能研判时是它的结论，否则是评级理由 */
  conclusion: string
  /** 引擎给出的评级理由：主体关联几项、行为线索几项、有没有法定情形的强证据 */
  rating_reason?: string
  /**
   * 这一次分析覆盖了多大范围。preliminary 表示有特征因缺资料没核：
   * 只传投标文件也能出初步结论，但界面上要标出来，不能让人把“没查”读成“没问题”。
   */
  scope?: AnalysisScope | null
  groups: RelationGroup[]
  categories: CategoryCoverage[]
  /** 待补数据 */
  missing: MissingData[]
  graph: RelationGraph
  timeline: AnalysisStep[]
  /** 规则命中、但经模型或规则排除的段数（公共素材、统一模板、照录招标文件） */
  excluded_count: number
  excluded_notes: string[]
  judgement: JudgementCount | null
  /** 项目级智能研判；这一次分析早于这个功能时为 null（内置项目没有这一项） */
  synthesis?: ProjectJudgement | null
}

/** 分析历史里的一次 */
export interface AnalysisRun {
  id: string
  started_at: string
  finished_at: string | null
  status: 'running' | 'finished' | 'failed'
  /** 标中是风险等级五档，标前是招标文件分析的三档 */
  grade: RiskGrade | TenderGrade | null
  group_count: number
  step: number
  step_count: number
  step_name: string
  /** 这一次属于哪个阶段；早期数据与内置项目没有这一项时按标中处理 */
  stage?: AnalysisStage
  /** 线索数：标中是线索，标前是问题条款 */
  finding_count?: number
  /** 分析方式：rule / rule+model */
  mode?: string
}

/* ---------------------------------- 材料 ---------------------------------- */

export type MaterialRole = 'tender' | 'bid' | 'platform' | 'evaluation'

export interface MaterialItem {
  id: string
  role: MaterialRole
  title: string
  file_name: string
  bidder_id: string | null
  bidder_name: string | null
  page_count: number
  size: number
  parse_status: 'pending' | 'parsed' | 'failed'
  version: number
  uploaded_at: string
  /** 真实项目才有：后端材料的 MIME，用来判断能否在线打开原文 */
  mime?: string | null
}

export interface MaterialSection {
  role: MaterialRole
  label: string
  /** 这类材料用来分析什么 */
  purpose: string
  items: MaterialItem[]
}

export interface MaterialBidder {
  id: string
  name: string
  document_count: number
  /** 投标文件都已解析 */
  ready: boolean
}

export interface MaterialBoard {
  project_id: string
  sections: MaterialSection[]
  bidders: MaterialBidder[]
  missing: MissingData[]
  /** 材料是否齐到可以开始分析 */
  ready: boolean
}

/* ---------------------------------- 招标文件分析（标前） ---------------------------------- */

export interface TenderIssue {
  id: string
  category: TenderCategoryKey
  title: string
  grade: TenderGrade
  /** 原文摘录 */
  quote: string
  page_no: number
  /** 真实项目才有：招标文件材料 id 与文件名，用来在阅读器里打开这一页 */
  document_id?: string | null
  file_name?: string | null
  /** 修改建议 */
  suggestion: string
  basis: string
  /** 真实项目才有：与标中线索同一套结构的详情——证据、事实、推断、下一步、模型意见、复核 */
  clue?: Clue
}

export interface TenderCheckResult {
  status: 'never' | 'running' | 'done'
  checked_at: string | null
  requirement_count: number
  issues: TenderIssue[]
  /** 以下真实项目才有：这一次分析的运行编号、结论等级、一句话结论与项目级智能研判 */
  run_id?: string | null
  grade?: TenderGrade | null
  conclusion?: string
  rating_reason?: string
  synthesis?: ProjectJudgement | null
  judgement?: JudgementCount | null
}

/* ---------------------------------- 风险分析报告 ---------------------------------- */

export interface ReportIssue {
  group_id: string
  bidders: string[]
  grade: RiskGrade
  /** 确认、待核、待复核的写进报告；已排除的不写 */
  review_status: ReviewVerdictValue
  conclusion: string
  /** 写进报告的线索：三问都在，证据只带编号 */
  clues: Array<{
    id: string
    title: string
    category: CategoryKey
    grade: RiskGrade
    rule_grade: RiskGrade
    model_opinion: ModelOpinion | null
    fact: string
    inference: string
    next_step: string
    evidence_ids: string[]
  }>
}

/** 报告里一条线索的完整证据（原文摘录，保留原件口径） */
export interface ReportEvidence {
  id: string
  bidder_name: string | null
  file_name: string
  page_no: number
  quote: string
}

/** 报告里一条线索的全部细节：三问、规则依据、智能体意见与复核状态 */
export interface ReportClue {
  id: string
  rule_id: string
  category: CategoryKey
  category_name: string
  title: string
  grade: RiskGrade
  fact: string
  reason: string
  other_explanations: string
  suggestion: string
  basis: string
  model_opinion: ModelOpinion | null
  model_reason: string | null
  model_confidence?: number | null
  fusion_decision?: string | null
  review_status: ReviewVerdictValue
  review_note: string
  evidence: ReportEvidence[]
}

export interface AnalysisReport {
  project: { id: string; name: string; industry: IndustryKey; procurement_mode: string }
  run_id: string
  generated_at: string
  grade: RiskGrade
  /** 检查摘要 */
  summary: {
    bidder_count: number
    document_count: number
    group_count: number
    clue_count: number
    excluded_count: number
    analysed: number
    paragraphs: string[]
  }
  issues: ReportIssue[]
  graph: RelationGraph
  /** 未分析事项 */
  unanalysed: Array<{ category: CategoryKey; reason: string }>
  /** 记录单 */
  record: { operator: string; reviewer: string | null; date: string | null }
  reviews: ReviewLog[]

  /* ---- 以下为正式报告版面使用的完整数据（旧数据源可以没有） ---- */
  /** 项目风险等级的一句话结论与定级依据 */
  rating_headline?: string
  rating_reason?: string
  /** 项目级智能研判（要点、依据线索） */
  judgement?: ProjectJudgement | null
  /** 全部线索（按证据等级与类别排序，含原文证据与模型意见） */
  clues?: ReportClue[]
  /** 问题大类归纳（条数、最高等级、占比、涉及规则） */
  category_rows?: Array<{ name: string; count: number; top_grade: string; share: string; rules: string }>
  /** 按投标人涉及的线索数 */
  bidder_counts?: Array<{ name: string; count: number }>
  /** 关联关系四列表格 */
  relation_columns?: string[]
  relation_rows?: Array<Record<string, string>>
  relation_note?: string
  /** 复核记录（每次复核一行） */
  review_records?: Array<Record<string, string>>
  /** 附录 */
  appendix?: {
    evidence_index?: Array<Record<string, string>>
    rules_version?: string
    law_versions?: string[]
  }
  /** 本次分析的过程步骤（报告“分析过程”附录用） */
  process?: Array<{ name: string; status: string; summary?: string }>
  /** 封面补充字段 */
  cover?: {
    stage: string
    procurement_mode: string
    compiler: string
    reviewer: string
    date: string
    materials: string
  }
  /** 问题大类表里的最高等级（供汇总图表用） */
  grade_counts?: Partial<Record<RiskGrade, number>>
}

export type ReportFormat = 'docx' | 'xlsx' | 'pdf'

/* ---------------------------------- 数据源 ---------------------------------- */

export interface ReviewInput {
  verdict: ReviewVerdict
  note: string
  /** 只复核其中几条线索时给出；不给出就是整组 */
  clue_ids?: string[]
}

/**
 * 页面取数据的唯一入口。夹具与接口各实现一份，页面不关心背后是哪一份。
 */
export interface DataSource {
  overview(): Promise<OverviewData>
  listProjects(): Promise<ProjectCard[]>
  getProject(id: string): Promise<ProjectDetail>
  getMaterials(projectId: string): Promise<MaterialBoard>
  /** 不给 runId 就是最近一次；还没有完成过的分析时为 null */
  getAnalysis(projectId: string, runId?: string): Promise<AnalysisResult | null>
  /** 正在进行的分析；没有则 null */
  getProgress(projectId: string): Promise<RunningAnalysis | null>
  listRuns(projectId: string): Promise<AnalysisRun[]>
  startAnalysis(projectId: string): Promise<void>
  reviewGroup(projectId: string, groupId: string, input: ReviewInput): Promise<RelationGroup>
  getReport(projectId: string, runId?: string): Promise<AnalysisReport>
  exportReport(projectId: string, runId: string | undefined, format: ReportFormat): Promise<void>
  getTenderCheck(projectId: string, runId?: string): Promise<TenderCheckResult>
  runTenderCheck(projectId: string): Promise<TenderCheckResult>
}
