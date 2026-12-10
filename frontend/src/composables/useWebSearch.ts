/**
 * 全网检索的取数与动作。状态常驻缓存；检索与按投标人检索是写操作，会出网并留痕。
 * 检索能力不可用时后端返回 409 WEB_SEARCH_UNAVAILABLE，这里原样抛出，由调用方如实说明。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'

import { webSearchApi } from '@/lib/api/websearch'
import type { WebLookupReply, WebSearchReply, WebSearchStatus } from '@/lib/types/websearch'

export function useWebSearchStatus() {
  return useQuery({ queryKey: ['web-search', 'status'], queryFn: () => webSearchApi.status(), staleTime: 60_000 })
}

export function useWebSearch() {
  return useMutation({
    mutationFn: (input: { query: string; project_id?: string | null }) => webSearchApi.search(input.query, input),
  })
}

export function useWebLookup(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (bidderIds?: string[]) => webSearchApi.lookup(projectId, bidderIds),
    // 检索结果落成外部事实，检索平台的记录表要跟着刷新
    onSuccess: (data: WebLookupReply) => {
      void queryClient.invalidateQueries({ queryKey: ['retrieval'] })
      void queryClient.invalidateQueries({ queryKey: ['project', projectId] })
      return data
    },
  })
}

export function isWebSearchUnavailable(error: unknown): boolean {
  return Boolean(error) && typeof error === 'object' && (error as { code?: string }).code === 'WEB_SEARCH_UNAVAILABLE'
}

export type { WebSearchReply, WebSearchStatus }
