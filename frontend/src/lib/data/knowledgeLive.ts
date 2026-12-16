/**
 * 知识库的数据源：以本单位的内部知识为主体，法规与规则是随系统发布的依据。
 *
 * 三个来源：
 *   1. 项目文档（document）、企业资料（company）、内部制度（policy）：本单位持续沉淀的内部知识，
 *      按项目的数据范围过滤，只读自己看得到的项目里沉淀出来的内容。
 *   2. 法规（regulation）：随系统装入的条文，逐条带来源与生效时间。
 *   3. 规则（rule）：规则库的规则在知识库里的条目，这里只用来给法规与文档做交叉引用，列表不单列。
 *
 * 项目材料在分析跑完后自动沉淀（后端 engine 里调 ingest），也可以在页面上一键补齐；
 * 同一份材料只沉淀一次，重跑不会堆重复条目。
 */
import { api } from '@/lib/api'
import type { KnowledgeCollection, KnowledgeItem } from '@/lib/types/knowledge'

export interface KnowledgeCount {
  key: KnowledgeCollection
  label: string
  count: number
  published: number
}

export interface KnowledgePage {
  items: KnowledgeItem[]
  total: number
}

/** 内部知识的三个集合：项目文档、企业资料、内部制度 */
export const INTERNAL_COLLECTIONS: readonly KnowledgeCollection[] = ['document', 'company', 'policy'] as const

export const COLLECTION_LABEL: Record<string, string> = {
  document: '项目文档',
  company: '企业资料',
  policy: '内部制度',
  regulation: '法规',
  rule: '规则',
  standard: '标准',
  example: '范例',
  case: '案例',
  term: '术语',
}

/** 集合的一句话说明：这一类收什么、怎么进来的 */
export const COLLECTION_HINT: Record<string, string> = {
  document: '各项目的招标、投标、评标材料；分析跑完后自动沉淀，同一份只沉淀一次',
  company: '投标人、关联企业的工商与资质资料；由检索补证或人工导入',
  policy: '本单位的采购管理办法、复核口径与操作规范',
  regulation: '招标投标与政府采购的法律、行政法规、部门规章；逐条带来源与生效时间',
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

const textOf = (value: unknown): string | null => (typeof value === 'string' && value.trim() ? value : null)

function itemOf(raw: unknown): KnowledgeItem {
  const row = asRecord(raw)
  return {
    id: String(row.id ?? ''),
    collection: String(row.collection ?? 'document') as KnowledgeItem['collection'],
    layer: String(row.layer ?? 'project') as KnowledgeItem['layer'],
    domain: textOf(row.domain),
    project_id: textOf(row.project_id),
    title: String(row.title ?? '未命名'),
    source: textOf(row.source),
    source_url: textOf(row.source_url),
    legal_level: textOf(row.legal_level),
    effective_from: textOf(row.effective_from),
    effective_to: textOf(row.effective_to),
    status: String(row.status ?? 'published') as KnowledgeItem['status'],
    origin: textOf(row.origin),
    project_name: textOf(row.project_name),
    created_at: textOf(row.created_at),
    updated_at: textOf(row.updated_at),
  } as KnowledgeItem
}

/** 项目文档：各项目沉淀进来的材料，按项目与标题检索，分页 */
export const documentApi = {
  async list(params: { page?: number; page_size?: number; q?: string; project_id?: string } = {}): Promise<KnowledgePage> {
    const search = new URLSearchParams()
    search.set('page', String(params.page ?? 1))
    search.set('page_size', String(params.page_size ?? 20))
    if (params.q) search.set('q', params.q)
    if (params.project_id) search.set('project_id', params.project_id)
    return pageOf(await api<unknown>(`/knowledge/documents?${search.toString()}`))
  },
}

function pageOf(data: unknown): KnowledgePage {
  const row = asRecord(data)
  const items = Array.isArray(row.items) ? row.items.map(itemOf) : []
  return { items, total: typeof row.total === 'number' ? row.total : items.length }
}

/**
 * 内部知识集合（企业资料、内部制度）与法规：走通用条目接口。
 * 默认只取已发布的；法规要连已废止的一起列出来（页面上标出状态），历史结论才查得到当时依据。
 */
export const internalApi = {
  async list(
    collection: KnowledgeCollection,
    params: { page?: number; page_size?: number; q?: string; includeDeprecated?: boolean } = {},
  ): Promise<KnowledgePage> {
    const search = new URLSearchParams()
    search.set('collection', collection)
    if (!params.includeDeprecated) search.set('status', 'published')
    search.set('page', String(params.page ?? 1))
    search.set('page_size', String(params.page_size ?? 20))
    if (params.q) search.set('q', params.q)
    return pageOf(await api<unknown>(`/knowledge/items?${search.toString()}`))
  },
}

/** 从项目的企业信息快照导入企业资料（幂等，不重复写入） */
export const companyApi = {
  importSnapshots: (projectId?: string) =>
    api<{ imported: number; skipped: number; total: number; projects: number }>(
      `/knowledge/company/import${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''}`,
      { method: 'POST' },
    ),
}

/** 一个项目沉淀了哪些材料 */
export const ingestApi = {
  run: (projectId: string) => api<{ ingested: number; skipped: number; total: number }>(`/projects/${projectId}/knowledge/ingest`, { method: 'POST' }),
}

/** 各集合的条数：内部知识按可见范围计，法规与规则照旧 */
export const countsApi = {
  async get(): Promise<KnowledgeCount[]> {
    const rows = (await api<{ items?: unknown[] } | unknown[]>('/knowledge/collections')) as unknown
    const list = Array.isArray(rows) ? rows : asRecord(rows).items
    const items = Array.isArray(list) ? list : []
    return items.map((raw) => {
      const row = asRecord(raw)
      return {
        key: String(row.key ?? '') as KnowledgeCollection,
        label: COLLECTION_LABEL[String(row.key ?? '')] ?? String(row.label ?? ''),
        count: Number(row.count ?? 0),
        published: Number(row.published ?? row.count ?? 0),
      }
    })
  },
}
