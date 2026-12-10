/**
 * 总览指挥台的取数组合式函数：直接调 GET /api/overview，不走夹具分流。
 * 有分析在跑时每两秒刷新一次（看进度），空闲时三十秒刷新一次（保持数字新鲜）。
 */
import { useQuery } from '@tanstack/vue-query'

import { overviewApi } from '@/lib/api/overview'

/** 有在跑的分析时的刷新间隔 */
const PROGRESS_INTERVAL = 2000
/** 空闲时的刷新间隔 */
const IDLE_INTERVAL = 30000

export function useOverviewData() {
  return useQuery({
    queryKey: ['overview'],
    queryFn: () => overviewApi.get(),
    refetchInterval: (query) => ((query.state.data?.running.length ?? 0) > 0 ? PROGRESS_INTERVAL : IDLE_INTERVAL),
  })
}
