/** 全链路追踪：一次分析的结论是怎么来的，逐环可查（GET /api/runs/{run_id}/trace）。 */

export type TraceStatus = 'done' | 'partial' | 'skipped' | 'failed' | 'pending' | 'running' | 'queued' | null

export interface TraceLink {
  key: 'materials' | 'rules' | 'entities' | 'model' | 'retrieval' | 'review'
  name: string
  status: TraceStatus
  /** 这一环做了什么，一句话 */
  summary: string
  count: number
}

export interface TraceMaterial {
  id: string
  file_name: string
  role: string
  role_name: string
  bidder_id: string | null
  parse_status: string
  page_count: number
}

export interface TraceStep {
  seq: number
  key: string
  name: string
  status: TraceStatus
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  summary: string
}

/** 一次模型调用或知识检索的留痕：只记摘要，不记原文全文与报文 */
export interface TraceCall {
  kind: string
  title?: string
  summary?: string
  duration_ms?: number
  status?: string
  model?: string
  tool?: string
  at?: string
  step?: string
  [key: string]: unknown
}

export interface TraceClue {
  id: string
  /** 项目级智能研判里引用它的序号；没被引用为空 */
  n: number | null
  rule_id: string
  category_name: string
  title: string
  grade: string
  judged_by: string
  fusion_decision: string | null
  model_grade: string | null
  model_reason: string | null
  review_status: string
  fact: string
  other_explanations: string
  suggestion: string
  basis: string
}

export interface RunTrace {
  run_id: string
  stage: string
  status: string
  mode: string
  mode_reason: string | null
  rating: string | null
  rating_reason: string | null
  started_at: string | null
  finished_at: string | null
  links: TraceLink[]
  materials: TraceMaterial[]
  steps: TraceStep[]
  model: {
    judge: { status: TraceStatus; detail: Record<string, unknown> | null }
    synthesis: { status: TraceStatus; detail: Record<string, unknown> | null }
    calls: TraceCall[]
    call_count: number
    paused: number
  }
  retrieval: TraceCall[]
  clues: TraceClue[]
  judgement: Record<string, unknown>
  coverage: Array<Record<string, unknown>>
  /** 规则库在这一次分析里做的调整；界面只显示特征名，不显示编号 */
  rule_state: {
    disabled: Array<{ code: string; name: string }>
    strength: Array<{ code: string; name: string; strength: string }>
  }
  reviews: { total: number; accept: number; reject: number; regrade: number }
}
