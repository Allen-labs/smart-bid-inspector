/**
 * 取数据的组合式函数。页面只认它们，不直接调数据源。
 * 读用 useQuery（带缓存、加载与出错状态），写用 useMutation，写完让相关的查询失效。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import type { MaybeRefOrGetter } from 'vue'
import { computed, toValue } from 'vue'

import { analysisSource } from '@/lib/data'
import type { ReviewInput } from '@/lib/types/analysis'

const idOf = (id: MaybeRefOrGetter<string>) => computed(() => toValue(id))

/** 进行中的分析每两秒看一次进度 */
const PROGRESS_INTERVAL = 2000

export function useOverview() {
  return useQuery({
    queryKey: ['overview'],
    queryFn: () => analysisSource.overview(),
    refetchInterval: (query) => ((query.state.data?.running.length ?? 0) > 0 ? PROGRESS_INTERVAL : false),
  })
}

export function useProjects() {
  return useQuery({ queryKey: ['projects'], queryFn: () => analysisSource.listProjects() })
}

export function useProject(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({ queryKey: computed(() => ['project', projectId.value]), queryFn: () => analysisSource.getProject(projectId.value), enabled: Boolean(projectId.value) })
}

export function useMaterials(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({ queryKey: computed(() => ['materials', projectId.value]), queryFn: () => analysisSource.getMaterials(projectId.value), enabled: Boolean(projectId.value) })
}

export function useAnalysis(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({ queryKey: computed(() => ['analysis', projectId.value]), queryFn: () => analysisSource.getAnalysis(projectId.value), enabled: Boolean(projectId.value) })
}

export function useProgress(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({
    queryKey: computed(() => ['progress', projectId.value]),
    queryFn: () => analysisSource.getProgress(projectId.value),
    enabled: Boolean(projectId.value),
    refetchInterval: PROGRESS_INTERVAL,
  })
}

export function useRuns(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({ queryKey: computed(() => ['runs', projectId.value]), queryFn: () => analysisSource.listRuns(projectId.value), enabled: Boolean(projectId.value) })
}

export function useReport(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({ queryKey: computed(() => ['report', projectId.value]), queryFn: () => analysisSource.getReport(projectId.value), enabled: Boolean(projectId.value) })
}

export function useTenderCheck(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({
    queryKey: computed(() => ['tender-check', projectId.value]),
    queryFn: () => analysisSource.getTenderCheck(projectId.value),
    enabled: Boolean(projectId.value),
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 1200 : false),
  })
}

/** 让一个项目的各处数据重新取：分析、进度、报告、总览 */
function useProjectRefresh() {
  const queryClient = useQueryClient()
  return (projectId: string) => {
    for (const key of ['project', 'analysis', 'progress', 'runs', 'report', 'materials']) void queryClient.invalidateQueries({ queryKey: [key, projectId] })
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
    void queryClient.invalidateQueries({ queryKey: ['overview'] })
  }
}

export function useStartAnalysis(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  const refresh = useProjectRefresh()
  return useMutation({
    mutationFn: () => analysisSource.startAnalysis(projectId.value),
    onSuccess: () => refresh(projectId.value),
  })
}

export function useReviewGroup(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  const refresh = useProjectRefresh()
  return useMutation({
    mutationFn: (input: { groupId: string } & ReviewInput) => analysisSource.reviewGroup(projectId.value, input.groupId, input),
    onSuccess: () => refresh(projectId.value),
  })
}

export function useRunTenderCheck(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => analysisSource.runTenderCheck(projectId.value),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['tender-check', projectId.value] }),
  })
}

export function useExportReport(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useMutation({
    mutationFn: (input: { runId: string | undefined; format: 'docx' | 'xlsx' }) => analysisSource.exportReport(projectId.value, input.runId, input.format),
  })
}
