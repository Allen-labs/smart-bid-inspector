/** 智能体工作记录的接口客户端：模型意见记录、能力三层与边界，一次取齐。 */
import { api } from '@/lib/api'
import type { AgentWorkbench, ModelOpinion } from '@/lib/types/agent'

export interface JudgementQuery {
  /** 只看一种模型意见：支持 / 推翻 / 存疑 */
  opinion?: ModelOpinion
  /** 最多取多少条；后端上限 200 */
  limit?: number
}

export const agentWorkbenchApi = {
  /**
   * 智能体的工作记录：库里送过模型的线索逐条列出，数字与能力状态都是当前真实值。
   * 当前用户看不到的项目不进统计。
   */
  judgements: (params?: JudgementQuery) => {
    const search = new URLSearchParams({ limit: String(params?.limit ?? 60) })
    if (params?.opinion) search.set('opinion', params.opinion)
    return api<AgentWorkbench>(`/assistant/judgements?${search.toString()}`)
  },
}
