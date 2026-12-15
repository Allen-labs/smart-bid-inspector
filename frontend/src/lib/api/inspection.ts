/** 审查运行、线索复核、审查过程、文本比对、响应对照、招标要求清单的接口客户端。归证据组维护。 */
import { ApiError, api } from '@/lib/api'
import { query } from '@/lib/api/http'
import type {
  BatchReviewResult,
  CompareResult,
  ConflictKind,
  Finding,
  FindingWire,
  GraphData,
  Matrix,
  Page,
  Requirement,
  RequirementConflict,
  Run,
  RunDetail,
  RunProcess,
  Stage,
} from '@/lib/types'
import type { RunTrace } from '@/lib/types/trace'

/** 接口还没交付：路由不存在或方法不允许。页面据此显示“功能建设中”，不弹错误页。 */
export function notDelivered(error: unknown): boolean {
  return error instanceof ApiError && [404, 405, 501].includes(error.status)
}

/**
 * 线索字段归一。契约 3.3 规定的是嵌套写法（model、citation_check、fusion、review）；
 * 过渡期后端把同一批字段平铺在顶层，两种都认，页面只面对 Finding。
 */
export function normalizeFinding(raw: FindingWire): Finding {
  const review = raw.review ?? null
  const model =
    raw.model !== undefined
      ? raw.model
      : raw.model_grade
        ? { grade: raw.model_grade, confidence: raw.model_confidence ?? 0, reason: raw.model_reason ?? '' }
        : null
  const citation =
    raw.citation_check !== undefined
      ? raw.citation_check
      : raw.citation_passed === null || raw.citation_passed === undefined
        ? null
        : { passed: raw.citation_passed, note: raw.citation_note ?? '' }
  const fusion =
    raw.fusion !== undefined ? raw.fusion : raw.fusion_decision ? { decision: raw.fusion_decision, inputs: [] } : null
  const { model_grade, model_confidence, model_reason, citation_passed, citation_note, fusion_decision, review: _review, ...rest } = raw
  return {
    ...rest,
    model,
    citation_check: citation,
    fusion,
    review_status: review?.status ?? raw.review_status,
    review_note: review?.note ?? raw.review_note,
    reviewer: review?.reviewer ?? raw.reviewer ?? null,
    reviewer_name: review?.reviewer_name ?? raw.reviewer_name ?? null,
    reviewed_at: review?.at ?? raw.reviewed_at ?? null,
    review_history: review?.history ?? raw.review_history ?? [],
    channel: raw.channel ?? 'finding',
  }
}

export const findingsApi = {
  /** 复核：采纳、驳回、改判。驳回与改判必须写理由；改判要给出新等级，并进入双人复核。 */
  review: (findingId: string, action: 'accept' | 'reject' | 'regrade', note: string, newGrade?: string) =>
    api<FindingWire>(`/findings/${findingId}/review`, {
      method: 'POST',
      json: { action, note, ...(newGrade ? { new_grade: newGrade } : {}) },
    }).then(normalizeFinding),
  /**
   * 批量复核。批量接口没交付时逐条走单条接口，结果照样逐条留痕；
   * 已经交付但某一条失败时不再重试，把失败原因原样带回来。
   */
  reviewMany: async (
    runId: string,
    body: { finding_ids: string[]; action: 'accept' | 'reject'; note: string },
  ): Promise<BatchReviewResult> => {
    try {
      return await api<BatchReviewResult>(`/runs/${runId}/reviews`, { method: 'POST', json: body })
    } catch (error) {
      if (!notDelivered(error)) throw error
      const failed: BatchReviewResult['failed'] = []
      let done = 0
      for (const id of body.finding_ids) {
        try {
          await api<FindingWire>(`/findings/${id}/review`, {
            method: 'POST',
            json: { action: body.action, note: body.note },
          })
          done += 1
        } catch (reason) {
          failed.push({ id, reason: reason instanceof Error ? reason.message : '复核没有成功' })
        }
      }
      return { done, failed, fallback: true }
    }
  },
}

export const runsApi = {
  recent: (limit = 8) => api<Array<Run & { project_name: string }>>(`/runs?limit=${limit}`),
  start: (projectId: string, stage: Stage) => api<Run>(`/projects/${projectId}/runs`, { method: 'POST', json: { stage } }),
  list: (projectId: string) => api<Run[]>(`/projects/${projectId}/runs`),
  get: (runId: string) =>
    api<Omit<RunDetail, 'findings'> & { findings: FindingWire[] }>(`/runs/${runId}`).then((detail) => ({
      ...detail,
      findings: (detail.findings ?? []).map(normalizeFinding),
    })),
  eventsUrl: (runId: string) => `/api/runs/${runId}/events`,
  /** 取消审查：还在跑的会在下一个检查点停下；服务重启后残留的“审查中”直接收尾。 */
  cancel: (runId: string) => api<Run>(`/runs/${runId}/cancel`, { method: 'POST' }),
  /** 全链路：材料、步骤、模型调用、知识检索、线索与复核，一屏看清结论怎么来的 */
  trace: (runId: string) => api<RunTrace>(`/runs/${runId}/trace`),
  /** 用同一项目、同一阶段重新审查，原记录保留。 */
  retry: (runId: string) => api<Run>(`/runs/${runId}/retry`, { method: 'POST' }),
  /** 关联图谱：节点是投标人，边是两家之间的线索，带线索编号。招标文件审查返回空图。 */
  graph: (runId: string) => api<GraphData>(`/runs/${runId}/graph`),
  /** 响应对照：招标要求与这家投标人的投标响应逐条对照。 */
  matrix: (projectId: string, bidderId: string, limit = 80) =>
    api<Matrix>(`/projects/${projectId}/matrix${query({ bidder: bidderId, limit })}`),
  /** 报告下载地址。format 取 docx（审查意见书）、xlsx（线索清单）、json（原始数据）。 */
  reportUrl: (runId: string, format: 'docx' | 'xlsx' | 'json' | 'pdf') => `/api/runs/${runId}/report?format=${format}`,
  /** 申请未脱敏导出：需要第二人确认，确认后返回带一次性凭证的下载地址。 */
  requestRawExport: (runId: string) =>
    api<{ approval_id: string | null; url: string | null }>(`/runs/${runId}/export-raw`, { method: 'POST' }),
  /** 单条复核的旧入口，等同于 findingsApi.review。 */
  review: (findingId: string, action: 'accept' | 'reject' | 'regrade', note: string, newGrade?: string) =>
    findingsApi.review(findingId, action, note, newGrade),
}

export const processApi = {
  /** 审查过程：每一步与其中的事件（模型调用、工具调用、校验、融合） */
  get: (runId: string) => api<RunProcess>(`/runs/${runId}/process`),
  /** 单条事件的报文：直接取审查过程里对应步骤的明细（已脱敏） */
  event: (runId: string, seq: number) =>
    api<RunProcess>(`/runs/${runId}/process`).then(
      (process) => (process.steps.find((step) => step.seq === seq) ?? null) as unknown as Record<string, unknown>,
    ),
  /** 排除日志：规则命中但被模型否定或证据不足而不出的项 */
  excluded: (runId: string) => api<FindingWire[]>(`/runs/${runId}/excluded`).then((list) => list.map(normalizeFinding)),
}

export const requirementsApi = {
  list: (projectId: string, params: { kind?: string; marker?: string; q?: string; page?: number } = {}) =>
    api<Page<Requirement>>(`/projects/${projectId}/requirements${query({ ...params, page_size: 100 })}`),
  extract: (projectId: string) => api<{ count: number }>(`/projects/${projectId}/requirements/extract`, { method: 'POST' }),
  update: (id: string, body: { text?: string; kind?: string; marker?: string; consequence?: string }) =>
    api<Requirement>(`/requirements/${id}`, { method: 'PATCH', json: body }),
  conflicts: (projectId: string, status: 'open' | 'resolved' = 'open') =>
    api<RequirementConflict[]>(`/projects/${projectId}/requirement-conflicts${query({ status })}`),
  resolve: (requirementId: string, body: { conflict_id: string; note?: string }) =>
    api<void>(`/requirements/${requirementId}/resolve`, { method: 'POST', json: body }),
}

/** 相似度分级：不低于 0.85 高度相似，0.6 到 0.85 部分相似，其余不标。 */
export type SimilarityLevel = 'high' | 'partial' | null

export function similarityLevel(similarity: number): SimilarityLevel {
  if (!Number.isFinite(similarity)) return null
  if (similarity >= 0.85) return 'high'
  if (similarity >= 0.6) return 'partial'
  return null
}

export function similarityPercent(similarity: number): string {
  if (!Number.isFinite(similarity)) return '—'
  return `${Math.round(similarity * 100)}%`
}

export const compareApi = {
  /** bidders 传两家或三家；后端按参与比对的投标人返回逐段对照。 */
  run: (projectId: string, bidderIds: string[], limit = 40) =>
    api<CompareResult>(`/projects/${projectId}/compare${query({ bidders: bidderIds.join(','), limit })}`),
}

export type { ConflictKind }
