/** 总览指挥台的接口客户端。后端已按当前用户的数据范围过滤，前端原样展示。 */
import { api } from '@/lib/api'
import type { OverviewSnapshot } from '@/lib/types/overview'

export const overviewApi = {
  get: () => api<OverviewSnapshot>('/overview'),
}
