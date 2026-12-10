/** 全网检索的接口客户端：查检索能力、按关键词检索、按投标人检索并落线索。 */
import { api } from '@/lib/api'
import type { WebLookupReply, WebSearchReply, WebSearchStatus } from '@/lib/types/websearch'

export const webSearchApi = {
  status: () => api<WebSearchStatus>('/web-search/status'),
  search: (query: string, options?: { project_id?: string | null; count?: number }) =>
    api<WebSearchReply>('/web-search', { method: 'POST', json: { query, count: 8, ...(options ?? {}) } }),
  /** 不传 bidder_ids 就是项目里的全部投标人 */
  lookup: (projectId: string, bidderIds?: string[]) =>
    api<WebLookupReply>(`/projects/${projectId}/web-lookup`, {
      method: 'POST',
      json: bidderIds?.length ? { bidder_ids: bidderIds } : {},
    }),
}
