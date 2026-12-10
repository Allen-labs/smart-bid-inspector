/**
 * 智能体数据源的真实实现：全部走 /api/assistant/judgements。
 * 以前的内存假数据（随机延迟的连通探测、没有后端的开关）已经删掉——
 * 模型配置由「模型服务」分区的 ModelSettingsPanel 直连 /api/models 完成。
 */
import { agentWorkbenchApi } from '@/lib/api/agentWorkbench'
import type { AgentSource } from '@/lib/types/agent'

export const liveAgentSource: AgentSource = {
  async getWorkbench() {
    // 一次取 60 条足够右栏展示；统计数由后端按全部送过模型的线索算出，与列表条数无关
    return agentWorkbenchApi.judgements({ limit: 60 })
  },
}
