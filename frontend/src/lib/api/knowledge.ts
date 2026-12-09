/**
 * 知识库的接口客户端。归知识组（前端）维护。
 *
 * 新接口按《接口与数据契约》3.6 调用 /api/knowledge/*；旧的 /api/kb 客户端在过渡期保留，
 * 供现有知识库文档的只读浏览使用。后端返回的形状有两种（详情是 {item, current_version, ...}，
 * 队列是 {item, version}），这里统一整理成界面类型，页面不再各自猜字段。
 */
import { ApiError, api } from '@/lib/api'
import { formRequest, query } from '@/lib/api/http'
import type {
  KbCollection,
  KbDocument,
  KbSearchHit,
  KbSeedResult,
  KnowledgeCollection,
  KnowledgeCollectionInfo,
  KnowledgeConflict,
  KnowledgeItem,
  KnowledgeItemDetail,
  KnowledgeLayer,
  KnowledgePromotion,
  KnowledgeQueueEntry,
  KnowledgeReview,
  KnowledgeRule,
  KnowledgeSearchHit,
  KnowledgeVersion,
  Page,
  PromotionStatus,
} from '@/lib/types'

export interface KnowledgeItemInput {
  collection: KnowledgeCollection
  layer: KnowledgeLayer
  domain?: string
  project_id?: string
  title: string
  source?: string
  source_url?: string
  legal_level?: string
  effective_from?: string
  effective_to?: string
  wording?: string
  credibility?: string
  content?: string
  file?: File
}

export interface KnowledgeSearchInput {
  query: string
  collections?: KnowledgeCollection[]
  layers?: KnowledgeLayer[]
  domain?: string
  project_id?: string
  at?: string
  top_k?: number
}

export interface KnowledgeListParams {
  collection?: string
  layer?: string
  domain?: string
  project_id?: string
  status?: string
  q?: string
  page?: number
  page_size?: number
}

/** 接口还没交付（404、405、501）：页面显示“暂未开放”或降级显示，不报错、不白屏。 */
export function isNotDelivered(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 405 || error.status === 501)
}

/** 没有权限（403）：页面给出只读说明，不弹报错页。 */
export function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403
}

/* ───────── 把后端形状整理成界面类型 ───────── */

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {}
}

function textOf(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function numberOf(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function boolOf(value: unknown): boolean | undefined {
  return typeof value === 'boolean' ? value : undefined
}

function normalizeVersion(raw: unknown): KnowledgeVersion {
  const row = asRecord(raw)
  return {
    id: String(row.id ?? ''),
    item_id: textOf(row.item_id),
    version_no: numberOf(row.version_no) ?? 1,
    content: typeof row.content === 'string' ? row.content : '',
    file_id: textOf(row.file_id),
    created_by: textOf(row.created_by) ?? '',
    created_at: String(row.created_at ?? ''),
    created_by_name: textOf(row.created_by_name) ?? textOf(row.created_by),
    note: textOf(row.note),
    state: textOf(row.state),
    scope: textOf(row.scope),
    embedding_status: textOf(row.embedding_status),
  }
}

function normalizeItem(raw: unknown): KnowledgeItem {
  const row = asRecord(raw)
  const nestedVersion = asRecord(row.version)
  return {
    id: String(row.id ?? ''),
    collection: (textOf(row.collection) ?? 'regulation') as KnowledgeCollection,
    layer: (textOf(row.layer) ?? 'shared') as KnowledgeLayer,
    domain: textOf(row.domain),
    project_id: textOf(row.project_id),
    title: String(row.title ?? ''),
    source: textOf(row.source),
    source_url: textOf(row.source_url),
    legal_level: textOf(row.legal_level),
    effective_from: textOf(row.effective_from),
    effective_to: textOf(row.effective_to),
    wording: textOf(row.wording),
    credibility: textOf(row.credibility) ?? numberOf(row.credibility),
    status: (textOf(row.status) ?? 'draft') as KnowledgeItem['status'],
    current_version_id: textOf(row.current_version_id),
    published_version_id: textOf(row.published_version_id),
    replaced_by: textOf(row.replaced_by),
    created_by: textOf(row.created_by) ?? '',
    reviewed_by: textOf(row.reviewed_by),
    published_at: textOf(row.published_at),
    created_at: String(row.created_at ?? ''),
    updated_at: String(row.updated_at ?? row.created_at ?? ''),
    version_no: numberOf(row.version_no) ?? numberOf(nestedVersion.version_no),
    project_name: textOf(row.project_name),
    created_by_name: textOf(row.created_by_name) ?? textOf(row.created_by),
    reviewed_by_name: textOf(row.reviewed_by_name) ?? textOf(row.reviewed_by),
    replaced_by_title: textOf(row.replaced_by_title),
    strength: textOf(row.strength),
    enabled: boolOf(row.enabled),
    hit_count: numberOf(row.hit_count),
    project_kind: textOf(row.project_kind),
    origin: textOf(row.origin),
    needs_recheck: boolOf(row.needs_recheck),
    recheck_reason: textOf(row.recheck_reason),
  }
}

function normalizeReview(raw: unknown, versions: KnowledgeVersion[]): KnowledgeReview {
  const row = asRecord(raw)
  const versionId = String(row.version_id ?? '')
  const version = versions.find((item) => item.id === versionId)
  return {
    id: String(row.id ?? ''),
    item_id: textOf(row.item_id),
    version_id: versionId,
    decision: row.decision === 'reject' ? 'reject' : 'approve',
    note: String(row.note ?? ''),
    reviewer: String(row.reviewer ?? ''),
    at: String(row.at ?? ''),
    reviewer_name: textOf(row.reviewer_name) ?? textOf(row.reviewer),
    version_no: numberOf(row.version_no) ?? version?.version_no ?? null,
  }
}

function normalizeRelatedRule(raw: unknown): { id: string; name: string; rule_id?: string | null; enabled?: boolean } {
  const row = asRecord(raw)
  return {
    id: String(row.id ?? ''),
    // 后端返回的是完整条目（title），契约里写的是 name；两种都接
    name: textOf(row.name) ?? textOf(row.title) ?? '未命名规则',
    rule_id: textOf(row.rule_id),
    enabled: boolOf(row.enabled),
  }
}

function normalizeDetail(raw: unknown): KnowledgeItemDetail {
  const row = asRecord(raw)
  // 后端详情是 {item, current_version, published_version, versions, reviews, related_rules}；
  // 兼容直接把条目字段平铺在顶层的情况。
  const itemRaw = 'item' in row ? row.item : row
  const base = normalizeItem(itemRaw)
  const versions = Array.isArray(row.versions) ? row.versions.map(normalizeVersion) : []
  const current = row.current_version
    ? normalizeVersion(row.current_version)
    : row.current
      ? normalizeVersion(row.current)
      : versions.find((version) => version.id === base.current_version_id) ?? versions[0] ?? null
  const published = row.published_version
    ? normalizeVersion(row.published_version)
    : versions.find((version) => version.id === base.published_version_id) ?? null
  const reviews = Array.isArray(row.reviews) ? row.reviews.map((review) => normalizeReview(review, versions)) : []
  const related = Array.isArray(row.related_rules) ? row.related_rules.map(normalizeRelatedRule).filter((rule) => rule.id) : []
  return { ...base, versions, reviews, current, published, related_rules: related }
}

function normalizeConflict(raw: unknown): KnowledgeConflict {
  const row = asRecord(raw)
  return {
    with_item_id: textOf(row.with_item_id) ?? textOf(row.item_id),
    relation: textOf(row.relation),
    item_id: textOf(row.item_id) ?? textOf(row.with_item_id),
    title: textOf(row.title),
    note: String(row.note ?? ''),
  }
}

function normalizeSearchHit(raw: unknown): KnowledgeSearchHit {
  const row = asRecord(raw)
  const bbox = Array.isArray(row.bbox) && row.bbox.length === 4 ? (row.bbox as [number, number, number, number]) : null
  return {
    item_id: String(row.item_id ?? ''),
    version_id: String(row.version_id ?? ''),
    chunk_id: String(row.chunk_id ?? ''),
    text: String(row.text ?? ''),
    page_no: numberOf(row.page_no),
    bbox,
    clause_no: textOf(row.clause_no),
    title: String(row.title ?? ''),
    collection: (textOf(row.collection) ?? 'regulation') as KnowledgeCollection,
    layer: (textOf(row.layer) ?? 'shared') as KnowledgeLayer,
    score: numberOf(row.score) ?? 0,
    layer_weight: numberOf(row.layer_weight) ?? 1,
    insufficient: boolOf(row.insufficient) ?? false,
    conflicts: Array.isArray(row.conflicts) ? row.conflicts.map(normalizeConflict) : [],
    source: textOf(row.source),
    source_url: textOf(row.source_url),
    file_id: textOf(row.file_id),
    status: textOf(row.status),
  }
}

function normalizeCollection(raw: unknown): KnowledgeCollectionInfo {
  const row = asRecord(raw)
  const layersRaw = asRecord(row.layers)
  const layers: Partial<Record<KnowledgeLayer, number>> = {}
  for (const layer of ['shared', 'domain', 'project'] as KnowledgeLayer[]) {
    const value = numberOf(layersRaw[layer])
    if (value !== null) layers[layer] = value
  }
  return {
    key: String(row.key ?? '') as KnowledgeCollection,
    label: String(row.label ?? row.key ?? ''),
    layers,
    count: numberOf(row.count) ?? undefined,
    published: numberOf(row.published) ?? undefined,
  }
}

function normalizePromotion(raw: unknown): KnowledgePromotion {
  const row = asRecord(raw)
  return {
    id: String(row.id ?? ''),
    source_type: String(row.source_type ?? ''),
    source_id: textOf(row.source_id),
    project_id: textOf(row.project_id),
    proposed_layer: (textOf(row.proposed_layer) ?? 'domain') as KnowledgeLayer,
    proposed_collection: (textOf(row.proposed_collection) ?? 'rule') as KnowledgeCollection,
    content: String(row.content ?? ''),
    note: String(row.note ?? ''),
    status: (textOf(row.status) ?? 'pending') as PromotionStatus,
    created_by: String(row.created_by ?? ''),
    created_at: String(row.created_at ?? ''),
    created_by_name: textOf(row.created_by_name) ?? textOf(row.created_by),
    project_name: textOf(row.project_name),
    source_label: textOf(row.source_label),
    decided_by: textOf(row.decided_by),
    decided_by_name: textOf(row.decided_by_name),
    decided_at: textOf(row.decided_at),
    decision_note: textOf(row.decision_note),
    item_id: textOf(row.item_id),
    title: textOf(row.title),
    source: textOf(row.source),
    extra: asRecord(row.extra),
  }
}

/** 后端有的接口返回数组、有的返回分页对象；两种都接，缺的字段按空处理。 */
function toPage<T>(data: unknown): Page<T> {
  if (Array.isArray(data)) return { items: data as T[], total: data.length }
  const page = asRecord(data)
  const items = Array.isArray(page.items) ? (page.items as T[]) : []
  return { items, total: numberOf(page.total) ?? items.length }
}

function toArray<T>(data: unknown): T[] {
  if (Array.isArray(data)) return data as T[]
  const page = asRecord(data)
  return Array.isArray(page.items) ? (page.items as T[]) : []
}

/** 只把有值的字段放进表单：空字符串会让后端的日期校验直接报错。 */
function appendIfPresent(form: FormData, key: string, value: string | number | undefined | null): void {
  if (value === undefined || value === null) return
  const text = String(value).trim()
  if (text) form.append(key, text)
}

export const knowledgeApi = {
  collections: async () => toArray<unknown>(await api<unknown>('/knowledge/collections')).map(normalizeCollection),
  list: async (params: KnowledgeListParams = {}) => {
    const data = await api<unknown>(`/knowledge/items${query({ ...params, page_size: params.page_size ?? 50 })}`)
    const page = toPage<unknown>(data)
    return { items: page.items.map(normalizeItem), total: page.total }
  },
  /** 新建草稿。带文件时走 multipart，否则只传正文。 */
  create: (input: KnowledgeItemInput) => {
    const { file, content, ...meta } = input
    if (!file) return api<KnowledgeItem>('/knowledge/items', { method: 'POST', json: { ...meta, content } })
    const form = new FormData()
    for (const [key, value] of Object.entries(meta)) appendIfPresent(form, key, value as string | undefined)
    appendIfPresent(form, 'content', content)
    form.append('file', file, file.name)
    return formRequest<KnowledgeItem>('/knowledge/items', 'POST', form)
  },
  get: async (id: string) => normalizeDetail(await api<unknown>(`/knowledge/items/${id}`)),
  /** 修改内容，生成新的草稿版本 */
  update: (
    id: string,
    body: {
      content?: string
      title?: string
      source?: string
      source_url?: string
      legal_level?: string
      wording?: string
      credibility?: string
      effective_from?: string
      effective_to?: string
      note?: string
      file?: File
    },
  ) => {
    const { file, ...rest } = body
    if (!file) return api<KnowledgeItem>(`/knowledge/items/${id}`, { method: 'PUT', json: rest })
    const form = new FormData()
    for (const [key, value] of Object.entries(rest)) appendIfPresent(form, key, value as string | undefined)
    form.append('file', file, file.name)
    return formRequest<KnowledgeItem>(`/knowledge/items/${id}`, 'PUT', form)
  },
  /** 提交审核。scope 取 domain 或 global；global 的发布需要第二人确认 */
  submit: (id: string, body: { note: string; scope: 'domain' | 'global' }) =>
    api<KnowledgeItem>(`/knowledge/items/${id}/submit`, { method: 'POST', json: body }),
  review: (id: string, body: { decision: 'approve' | 'reject'; note: string }) =>
    api<KnowledgeItem>(`/knowledge/items/${id}/review`, { method: 'POST', json: body }),
  publish: (id: string) => api<unknown>(`/knowledge/items/${id}/publish`, { method: 'POST' }),
  deprecate: (id: string, body: { reason: string; replaced_by?: string }) =>
    api<KnowledgeItem>(`/knowledge/items/${id}/deprecate`, { method: 'POST', json: body }),
  /** 待审队列：后端返回 {items:[{item, version}], total} */
  reviewQueue: async () => {
    const page = toPage<unknown>(await api<unknown>('/knowledge/review-queue'))
    const items: KnowledgeQueueEntry[] = page.items.map((raw) => {
      const row = asRecord(raw)
      return {
        item: normalizeItem('item' in row ? row.item : raw),
        version: normalizeVersion(row.version ?? {}),
      }
    })
    return { items, total: page.total }
  },
  search: async (input: KnowledgeSearchInput) =>
    toArray<unknown>(await api<unknown>('/knowledge/search', { method: 'POST', json: input })).map(normalizeSearchHit),
  project: (projectId: string) => api<Record<string, unknown[]>>(`/projects/${projectId}/knowledge`),
  /** 原件地址。契约 3.6 没有列这个接口，后端没交付时页面改为提示，不打开一个报错的窗口。 */
  fileUrl: (itemId: string) => `/api/knowledge/items/${itemId}/file`,
  /** 先探一下原件在不在，再决定能不能打开。 */
  async hasOriginal(itemId: string): Promise<boolean> {
    try {
      const response = await fetch(knowledgeApi.fileUrl(itemId), { method: 'HEAD' })
      return response.ok
    } catch {
      return false
    }
  },
  rules: async (params: { status?: string; collection?: string; domain?: string; q?: string } = {}) =>
    toPage<KnowledgeRule>(await api<unknown>(`/knowledge/rules${query(params)}`)),
  updateRule: (
    id: string,
    body: { enabled?: boolean; strength?: 'strong' | 'weak'; effective_from?: string; effective_to?: string },
  ) => api<KnowledgeRule>(`/knowledge/rules/${id}`, { method: 'PUT', json: body }),
  promotions: async (status: PromotionStatus = 'pending') => {
    const page = toPage<unknown>(await api<unknown>(`/knowledge/promotions${query({ status })}`))
    return { items: page.items.map(normalizePromotion), total: page.total }
  },
  /** 建议沉淀：把一条线索或一段文字提名为知识候选 */
  promote: (body: {
    source_type: string
    source_id: string
    project_id?: string
    proposed_layer: KnowledgeLayer
    proposed_collection: KnowledgeCollection
    content: string
    note?: string
  }) => api<KnowledgePromotion>('/knowledge/promotions', { method: 'POST', json: body }),
  reviewPromotion: (
    id: string,
    body: { decision: 'approve' | 'reject'; note: string; layer?: KnowledgeLayer; collection?: KnowledgeCollection },
  ) => api<KnowledgePromotion>(`/knowledge/promotions/${id}/review`, { method: 'POST', json: body }),
  /** 领域包：领域知识的“适用域”从这里取。接口未交付时页面改用条目里已有的领域。 */
  domainPacks: async () => toArray<{ id: string; name: string; enabled?: boolean }>(await api<unknown>('/domain-packs')),
}

/* ───────── 过渡期沿用的旧客户端（/api/kb），新接口交付后删除 ───────── */

export interface KbImportInput {
  file: File
  collection: string
  title: string
  source?: string
  legal_level?: string
  effective_from?: string
  effective_to?: string
}

export const kbApi = {
  collections: () => api<KbCollection[]>('/kb/collections'),
  documents: (collection: string, page = 1, size = 20) =>
    api<Page<KbDocument>>(`/kb/documents${query({ collection, page, size })}`),
  search: (q: string, collection: string, limit = 10) =>
    api<KbSearchHit[]>(`/kb/search${query({ q, collection, limit })}`),
  /** 知识文档的原件地址。PDF 直接在浏览器里显示。 */
  fileUrl: (id: string) => `/api/kb/documents/${id}/file`,
  /** 没有原件的条目（规则种子这类只有分段）取正文，拼成一段纯文本 */
  content: (id: string) =>
    api<{ id: string; title: string; collection: string; source: string | null; has_original: boolean; text: string }>(
      `/kb/documents/${id}/content`,
    ),
  /** 一键导入内置规则包，返回新增篇数。 */
  seed: () => api<KbSeedResult>('/kb/seed', { method: 'POST' }),
  remove: (id: string) => api<void>(`/kb/documents/${id}`, { method: 'DELETE' }),
  importDocument: (input: KbImportInput) => {
    const form = new FormData()
    form.append('file', input.file, input.file.name)
    form.append('collection', input.collection)
    form.append('title', input.title)
    appendIfPresent(form, 'source', input.source)
    appendIfPresent(form, 'legal_level', input.legal_level)
    appendIfPresent(form, 'effective_from', input.effective_from)
    appendIfPresent(form, 'effective_to', input.effective_to)
    return formRequest<KbDocument>('/kb/documents', 'POST', form)
  },
}
