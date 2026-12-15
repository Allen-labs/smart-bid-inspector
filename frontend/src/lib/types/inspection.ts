/** 审查运行、线索、图谱、响应对照、文本比对、招标要求清单：对应后端 app/schemas/inspection.py 与《接口与数据契约》3.3、3.4。 */

export type Stage = 'pre' | 'mid'
export type RunStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export type StepStatus = 'running' | 'done' | 'failed' | 'skipped'
export type ReviewStatus = 'pending' | 'accepted' | 'rejected'
export type ReviewAction = 'accept' | 'reject' | 'regrade'
export type RuleStrength = 'strong' | 'weak'
export type Channel = 'finding' | 'excluded' | 'needs_human'

export interface ReviewRecord {
  id: number
  finding_id?: string
  action: ReviewAction
  old_grade: string | null
  new_grade: string | null
  note: string
  reviewer: string | null
  reviewer_name?: string | null
  created_at: string
}

export interface Evidence {
  document_id: string
  file_name: string
  bidder_id: string | null
  bidder_name: string | null
  /** 0 表示没有页码（Word 文档的文档属性、平台导出数据） */
  page_no: number
  bbox: [number, number, number, number] | null
  quote: string
}

/** 模型结论。模型没有参与时为 null，原因看线索的 judged_by 与运行的 mode_reason。 */
export interface ModelVerdict {
  grade: string
  confidence: number
  reason: string
}

export interface CitationCheck {
  passed: boolean
  note: string
}

export interface FusionDecision {
  decision: string
  inputs: Array<{ name: string; value: string }>
}

/** 契约 3.3 里的复核快照：状态、意见、复核人与历史。 */
export interface ReviewSnapshot {
  status: ReviewStatus
  note: string
  reviewer: string | null
  reviewer_name: string | null
  at: string | null
  history: ReviewRecord[]
}

export interface Finding {
  id: string
  run_id: string
  stage: Stage
  rule_id: string
  category: string
  category_name: string
  title: string
  grade: string
  confidence: number
  /** 条款规定的客观事实 */
  fact: string
  reason: string
  other_explanations: string
  suggestion: string
  basis: string
  judged_by: 'rule' | 'rule+model'
  evidence: Evidence[]
  document_id: string | null
  bidder_id: string | null
  review_status: ReviewStatus
  review_note: string
  reviewer: string | null
  reviewer_name?: string | null
  reviewed_at: string | null
  /** 复核历史：按时间倒序，改判与多次复核都保留 */
  review_history: ReviewRecord[]
  created_at: string
  /** 规则强度：强规则单独即可定级，弱规则需要模型或证据支持 */
  rule_strength?: RuleStrength
  model?: ModelVerdict | null
  citation_check?: CitationCheck | null
  fusion?: FusionDecision | null
  /** 进线索、进排除日志、进待人工确认 */
  channel?: Channel
  /** 排除原因：规则命中但被模型否定或证据不足 */
  excluded_reason?: string | null
}

/**
 * 后端可能给的两种线索写法：契约 3.3 的嵌套字段，或过渡期把同一批字段平铺在顶层。
 * 接口客户端把两种都归一成 Finding，页面只认 Finding。
 */
export interface FindingWire extends Omit<Finding, 'model' | 'citation_check' | 'fusion' | 'review_history'> {
  model?: ModelVerdict | null
  citation_check?: CitationCheck | null
  fusion?: FusionDecision | null
  model_grade?: string | null
  model_confidence?: number | null
  model_reason?: string | null
  citation_passed?: boolean | null
  citation_note?: string | null
  fusion_decision?: string | null
  review?: ReviewSnapshot | null
  review_history?: ReviewRecord[]
}

export interface RunStep {
  id: number
  seq: number
  key: string
  name: string
  status: StepStatus
  detail: Record<string, unknown>
  started_at: string
  finished_at: string | null
}

/** 标中八项特征里某一类的核查状态：已核 / 未核（缺资料时写明缺什么） */
export interface CoverageItem {
  category: string
  name: string
  status: '已核' | '未核'
  missing: string
  findings: number
  statutory: boolean
}

export interface Run {
  id: string
  project_id: string
  stage: Stage
  status: RunStatus
  mode: 'rule' | 'rule+model'
  /** 中文说明为什么是这种审查方式 */
  mode_reason?: string | null
  /** 模型是否因连续失败被暂停调用 */
  circuit?: boolean | null
  summary: Record<string, unknown>
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  finding_count: number
}

/** 审查过程里的一条事件：模型调用、工具调用、检索、校验、融合、降级、出错 */
export type ProcessEventKind =
  | 'step'
  | 'llm_call'
  | 'tool_call'
  | 'retrieve'
  | 'citation_check'
  | 'fusion'
  | 'fallback'
  | 'error'

export interface ProcessEvent {
  seq: number
  kind: ProcessEventKind
  title: string
  summary: string
  at: string
  duration_ms?: number | null
  prompt_tokens?: number | null
  completion_tokens?: number | null
  model?: string | null
  has_payload: boolean
}

export interface ProcessStep extends RunStep {
  events: ProcessEvent[]
}

export interface RunProcess {
  run_id?: string
  stage?: string
  status?: string
  mode?: string
  mode_reason?: string | null
  created_at?: string
  started_at?: string | null
  finished_at?: string | null
  steps: ProcessStep[]
  /** 逐次模型调用明细（来源：步骤 detail 里的调用明细） */
  events?: ProcessEvent[]
  event_count?: number
}

export interface RunDetail extends Run {
  steps: RunStep[]
  findings: Finding[]
  /** 待处理事项：材料缺失、需外部核验、扫描件、解析失败、模型研判、只有一家投标、未核 */
  issues: Issue[]
}

export type IssueKind = 'material' | 'external' | 'scanned' | 'parse' | 'model' | 'single' | 'range'

export interface Issue {
  kind: IssueKind
  kind_label: string
  title: string
  detail: string
  impact: string
  /** 下一步：页内跳转的地址；没有可做的动作时为 null */
  action: { label: string; to: string } | null
}

export interface GraphNode {
  id: string
  label: string
  findings: number
  grade: string | null
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  rule_id: string
  category: string
  label: string
  grade: string | null
  count: number
  evidence: string[]
  titles: string[]
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export type Verdict = '满足' | '正偏离' | '负偏离' | '未响应' | '无法判断'

export interface MatrixRow {
  kind: string
  text: string
  clause_no: string | null
  marker: string | null
  marker_meaning: string | null
  consequence: string | null
  page_no: number
  bbox: [number, number, number, number] | null
  file_name: string
  /** 招标文件的编号：点开原文要用 */
  document_id: string
  checks: Array<{ value: string; verdict: Verdict; found: string }>
  verdict: Verdict
  note: string
  match: {
    text: string
    page_no: number
    bbox: [number, number, number, number] | null
    document_id: string
    file_name: string
    shared_words: string
  } | null
}

export interface Matrix {
  project_id: string
  bidder: { id: string; name: string }
  tender_files: number
  bid_files: number
  total: number
  shown: number
  limit: number
  counts: Record<Verdict, number>
  errors: string[]
  rows: MatrixRow[]
}

/** 文本比对（两家投标文件逐段对照） */
export interface CompareBidder {
  id: string
  name: string
}

export interface CompareSide {
  text: string
  page_no: number | null
  bidder_id: string
  /** 这一段所在的文件：点“查看原文”要靠它 */
  document_id: string
  file_name: string
  bbox: [number, number, number, number] | null
}

export interface CompareRow {
  a: CompareSide
  /** 两家比对时必有；三家并排时某家没匹配到相近段落可能为空 */
  b: CompareSide | null
  /** 三家并排的第三列 */
  c?: CompareSide | null
  similarity: number
  /** 三家并排时逐家相似度：投标人 id -> 相似度 */
  similarities?: Record<string, number>
}

export interface CompareResult {
  bidders: CompareBidder[]
  rows: CompareRow[]
  /** 相似度门槛：不低于 high 标高度相似，不低于 partial 标部分相似 */
  thresholds?: { high: number; partial: number }
  /** 达到门槛的段落总数（接口按 limit 截断） */
  total?: number
}

/** 招标要求清单的一条 */
export interface Requirement {
  id: string
  kind: string
  marker: string | null
  text: string
  consequence: string | null
  page_no: number
  bbox: [number, number, number, number] | null
  document_id: string
  priority: number | null
  source: 'extracted' | 'manual'
  conflicts: RequirementConflict[]
}

export type ConflictKind = 'score_sum' | 'value_inconsistent' | 'no_consequence' | 'qualification_overlap' | 'unmeasurable'

export interface RequirementConflict {
  id: string
  kind: ConflictKind
  kind_label: string
  requirement_ids: string[]
  detail: string
  status: 'open' | 'resolved'
}

/** 批量复核的结果：成功的条数与失败的条目及原因 */
export interface BatchReviewResult {
  done: number
  failed: Array<{ id: string; reason: string }>
  /** 批量接口还没交付时，逐条复核走单条接口，这里记下实际成功的条数 */
  fallback?: boolean
}
