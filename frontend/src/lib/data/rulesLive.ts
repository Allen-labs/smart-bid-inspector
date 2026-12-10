/**
 * 规则库的真实数据源：直接调后端 /api/rules。
 * 这里不做任何内存缓存或本地回退——后端连不上就让页面显示出错与重试，
 * 因为启停与强度只有后端那一份数据，前端造不出可信的替身。
 */
import { rulesApi } from '@/lib/api/rules'
import type { RuleInput, RuleLibrary, RuleLibrarySource, Rule, RuleStage } from '@/lib/types/library'

export const liveRuleLibrary: RuleLibrarySource = {
  async getLibrary(stage?: RuleStage): Promise<RuleLibrary> {
    return rulesApi.list(stage)
  },

  async updateRule(code: string, input: RuleInput): Promise<Rule> {
    return rulesApi.update(code, input)
  },
}
