/**
 * 取数据的组合式函数。页面只认它们，不直接调数据源。
 * 读用 useQuery（带缓存、加载与出错状态），写用 useMutation，写完让相关的查询失效。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import type { MaybeRefOrGetter } from 'vue'
import { computed, toValue } from 'vue'

import { useOverviewData } from '@/composables/useOverviewData'
import { analysisSource } from '@/lib/data'
import { findingsApi } from '@/lib/api/inspection'
import type { ReviewInput } from '@/lib/types/analysis'

const idOf = (id: MaybeRefOrGetter<string>) => computed(() => toValue(id))

/** 进行中的分析每两秒看一次进度 */
const PROGRESS_INTERVAL = 2000

export function useOverview() {
  // 总览已换成 /api/overview 的真实接口：有在跑的分析每两秒刷新，空闲三十秒
  return useOverviewData()
}

/**
 * 项目列表。每一项都要再查运行、成员、投标人与线索，项目一多就是几十个请求，
 * 所以浮在每一页上的命令面板、智能助手按需打开，别让打开任意一页都先跑一遍列表。
 */
export function useProjects(enabled?: MaybeRefOrGetter<boolean>) {
  return useQuery({
    queryKey: ['projects'],
    queryFn: () => analysisSource.listProjects(),
    enabled: enabled === undefined ? true : computed(() => Boolean(toValue(enabled))),
  })
}

export function useProject(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({ queryKey: computed(() => ['project', projectId.value]), queryFn: () => analysisSource.getProject(projectId.value), enabled: Boolean(projectId.value) })
}

export function useMaterials(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({ queryKey: computed(() => ['materials', projectId.value]), queryFn: () => analysisSource.getMaterials(projectId.value), enabled: Boolean(projectId.value) })
}

/** 投标文件分析（标中）的结果：不给运行编号就是最近一次完成的 */
export function useAnalysis(id: MaybeRefOrGetter<string>, runId?: MaybeRefOrGetter<string | undefined>) {
  const projectId = idOf(id)
  const run = computed(() => (runId ? toValue(runId) : undefined))
  return useQuery({
    queryKey: computed(() => (run.value ? ['analysis', projectId.value, run.value] : ['analysis', projectId.value])),
    queryFn: () => analysisSource.getAnalysis(projectId.value, run.value || undefined),
    enabled: Boolean(projectId.value),
  })
}

export function useProgress(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  return useQuery({
    queryKey: computed(() => ['progress', projectId.value]),
    queryFn: () => analysisSource.getProgress(projectId.value),
    enabled: Boolean(projectId.value),
    // 只有确实有分析在跑时才每两秒轮询；空闲时不再空转请求，靠分析启动/完成后的失效刷新
    refetchInterval: (query: { state: { data?: unknown } }) => (query.state.data ? PROGRESS_INTERVAL : false),
    // 项目页关了（例如项目被删除后跳走）就别再轮询：离开后还在查一个已删的编号，只会在控制台留一条 404
    refetchIntervalInBackground: false,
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

/** 招标文件分析（标前）的结果：不给运行编号就是最近一次完成的 */
export function useTenderCheck(id: MaybeRefOrGetter<string>, runId?: MaybeRefOrGetter<string | undefined>) {
  const projectId = idOf(id)
  const run = computed(() => (runId ? toValue(runId) : undefined))
  return useQuery({
    queryKey: computed(() => (run.value ? ['tender-check', projectId.value, run.value] : ['tender-check', projectId.value])),
    queryFn: () => analysisSource.getTenderCheck(projectId.value, run.value || undefined),
    enabled: Boolean(projectId.value),
    refetchInterval: (query) => (query.state.data?.status === 'running' ? 1200 : false),
  })
}

/**
 * 复核招标文件分析的一条线索。与标中一样走线索复核接口，确认、排除、待核三种结论；
 * 复核后让这一项目的招标文件分析结果、项目与总览重新取。
 */
export function useReviewTenderIssue(id: MaybeRefOrGetter<string>) {
  const projectId = idOf(id)
  const refresh = useProjectRefresh()
  return useMutation({
    mutationFn: (input: { issueId: string } & ReviewInput) => {
      const note =
        input.note.trim() ||
        (input.verdict === 'excluded'
          ? '排除：条款有合理依据，不计入问题清单'
          : input.verdict === 'to_verify'
            ? '【待核】依据还不够，需向采购人核实'
            : '确认：条款成立，写入风险分析报告')
      const action = input.verdict === 'excluded' ? 'reject' : 'accept'
      return findingsApi.review(input.issueId, action, input.verdict === 'to_verify' ? `【待核】${note.replace('【待核】', '')}` : note)
    },
    onSuccess: () => refresh(projectId.value),
  })
}

/** 让一个项目的各处数据重新取：分析、进度、报告、总览 */
function useProjectRefresh() {
  const queryClient = useQueryClient()
  return (projectId: string) => {
    for (const key of ['project', 'analysis', 'progress', 'runs', 'report', 'materials', 'tender-check']) void queryClient.invalidateQueries({ queryKey: [key, projectId] })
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
    mutationFn: (input: { runId: string | undefined; format: 'docx' | 'xlsx' | 'pdf' }) => analysisSource.exportReport(projectId.value, input.runId, input.format),
  })
}
