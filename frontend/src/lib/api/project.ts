/** 项目、投标人、材料的接口客户端。归流程组维护。 */
import { ApiError, api, apiErrorFrom, offlineError } from '@/lib/api'
import { query } from '@/lib/api/http'
import type {
  Bidder,
  BidderBatchResult,
  BidderCreate,
  Document,
  DocumentRole,
  Page,
  Project,
  ProjectCreate,
  ProjectMember,
  ProjectStats,
  ProjectUpdate,
} from '@/lib/types'

/** 后端还没起来：页面显示“正在启动”并给出预计时间，不弹报错页。 */
export function isBackendStarting(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'NET_UNREACHABLE'
}

/** 接口还没交付（404、405、501）：页面显示“功能建设中”或降级显示，不报错、不白屏。 */
export function isNotDelivered(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 405 || error.status === 501)
}

export const projectsApi = {
  list: (q = '', page = 1, size = 20) => api<Page<Project>>(`/projects${query({ q, page, size })}`),
  stats: () => api<ProjectStats>('/projects/stats'),
  get: (id: string) => api<Project>(`/projects/${id}`),
  create: (body: ProjectCreate) => api<Project>('/projects', { method: 'POST', json: body }),
  /** 改名称、行业与分组、指定复核人、三项分析开关、推进阶段与归档 */
  update: (id: string, body: ProjectUpdate) => api<Project>(`/projects/${id}`, { method: 'PATCH', json: body }),
  remove: (id: string) => api<void>(`/projects/${id}`, { method: 'DELETE' }),
}

export const membersApi = {
  /** 后端返回 { items, total }；这里按调用方的既有约定归一化成数组 */
  list: (projectId: string) =>
    api<Page<ProjectMember>>(`/projects/${projectId}/members`).then((page) => page.items ?? []),
  add: (projectId: string, body: { user_id: string; role_in_project: 'owner' | 'member' | 'reviewer' }) =>
    api<ProjectMember>(`/projects/${projectId}/members`, { method: 'POST', json: body }),
  remove: (projectId: string, userId: string) => api<void>(`/projects/${projectId}/members/${userId}`, { method: 'DELETE' }),
}

export const biddersApi = {
  list: (projectId: string) => api<Page<Bidder>>(`/projects/${projectId}/bidders`),
  create: (projectId: string, body: BidderCreate) =>
    api<Bidder>(`/projects/${projectId}/bidders`, { method: 'POST', json: body }),
  /** 整个文件夹拖入时批量建档：按名称去重，已存在的原样返回。 */
  createMany: (projectId: string, bidders: BidderCreate[]) =>
    api<BidderBatchResult>(`/projects/${projectId}/bidders/batch`, {
      method: 'POST',
      json: { bidders },
    }),
  /**
   * 批量建档，接口未交付时退回逐个建档。
   * 整个文件夹拖入时一次可能有十几家投标人，批量接口没上线也不能让人一家一家点。
   */
  async createManyOrSequential(projectId: string, names: string[]): Promise<BidderBatchResult> {
    const unique = [...new Set(names.map((name) => name.trim()).filter(Boolean))]
    if (!unique.length) return { created: [], existing: [] }
    const body: BidderCreate[] = unique.map((name) => ({ name, credit_code: null, package_no: null, note: null }))
    try {
      const result = await biddersApi.createMany(projectId, body)
      return { created: result?.created ?? [], existing: result?.existing ?? [] }
    } catch (error) {
      if (!isNotDelivered(error)) throw error
    }
    // 批量接口未交付：先看项目里已经有哪些投标人，同名的不重复建
    const existing = (await biddersApi.list(projectId)).items ?? []
    const byName = new Map(existing.map((bidder) => [bidder.name.trim(), bidder]))
    const created: Bidder[] = []
    const found: Bidder[] = []
    for (const name of unique) {
      const hit = byName.get(name)
      if (hit) {
        found.push(hit)
        continue
      }
      created.push(await biddersApi.create(projectId, { name, credit_code: null, package_no: null, note: null }))
    }
    return { created, existing: found }
  },
  update: (id: string, body: Partial<BidderCreate>) => api<Bidder>(`/bidders/${id}`, { method: 'PUT', json: body }),
  remove: (id: string) => api<void>(`/bidders/${id}`, { method: 'DELETE' }),
}

export const documentsApi = {
  list: (projectId: string, params: { role?: DocumentRole; bidder_id?: string } = {}) =>
    api<Page<Document>>(`/projects/${projectId}/documents${query(params)}`),
  remove: (projectId: string, id: string) => api<void>(`/projects/${projectId}/documents/${id}`, { method: 'DELETE' }),
  /** 改标题或归属投标人；改完解析状态回落为待解析，下次分析重读 */
  update: (projectId: string, id: string, body: { title?: string; bidder_id?: string | null }) =>
    api<Document>(`/projects/${projectId}/documents/${id}`, { method: 'PATCH', json: body }),
  /** 原文件地址。PDF 由后端按内联返回，浏览器直接预览；其他格式下载。 */
  fileUrl: (id: string) => `/api/documents/${id}/file`,
  /** 解析后的正文段落，供原文对照取上下文 */
  content: (id: string) => api<{ document_id: string; file_name: string; page_count: number; blocks: Array<{ page_no: number; kind: string; text: string }> }>(`/documents/${id}/content`),
}

export interface UploadResult {
  document: Document
  /** true 表示同一投标人名下已经有内容相同的文件，后端没有重复保存。 */
  duplicate: boolean
}

export interface UploadHandle {
  promise: Promise<UploadResult>
  abort: () => void
}

/** 上传带进度，所以用 XMLHttpRequest 而不是 fetch。返回句柄，便于取消。 */
export function uploadDocument(
  projectId: string,
  file: File,
  role: DocumentRole,
  bidderId: string | null = null,
  onProgress?: (percent: number) => void,
  /** 同一份材料的第几版：重新上传答疑版、更正版时传 2、3…；不传按第 1 版 */
  options: { version?: number; title?: string } = {},
): UploadHandle {
  let request: XMLHttpRequest | null = null
  const promise = new Promise<UploadResult>((resolve, reject) => {
    const form = new FormData()
    form.append('file', file, file.name)
    form.append('role', role)
    if (bidderId) form.append('bidder_id', bidderId)
    if (options.version && options.version > 1) form.append('version', String(options.version))
    if (options.title) form.append('title', options.title)

    request = new XMLHttpRequest()
    request.open('POST', `/api/projects/${projectId}/documents`)
    request.responseType = 'json'
    // 10 分钟：100 MB 的文件在慢盘上也要能传完
    request.timeout = 10 * 60 * 1000
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(Math.round((event.loaded / event.total) * 100))
    }
    request.onerror = () => reject(offlineError('上传文件'))
    request.ontimeout = () =>
      reject(apiErrorFrom(0, { code: 'NET_TIMEOUT', message: '上传超时，请确认慧眼识标仍在运行后重试' }))
    request.onabort = () => reject(apiErrorFrom(0, { code: 'UPLOAD_CANCELLED', message: '已取消上传' }))
    request.onload = () => {
      if (request && (request.status === 200 || request.status === 201)) {
        resolve({ document: request.response as Document, duplicate: request.status === 200 })
      } else {
        reject(apiErrorFrom(request?.status ?? 0, (request?.response as Parameters<typeof apiErrorFrom>[1]) ?? null))
      }
    }
    request.send(form)
  })
  return { promise, abort: () => request?.abort() }
}
