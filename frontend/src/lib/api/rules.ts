/**
 * 规则库的接口客户端：GET /api/rules 全貌、PUT /api/rules/{code} 改启停与强度。
 * 规则内容以领域包为准；界面上的启停、强度改动在下一次分析起生效。
 */
import { api } from '@/lib/api'
import type { RuleInput, RuleLibrary, RuleStage, Rule, RuleTemplate } from '@/lib/types/library'

export const rulesApi = {
  /** stage 省略时返回招标文件规则与投标文件规则的全部条目 */
  list: (stage?: RuleStage) => api<RuleLibrary>(`/rules${stage ? `?stage=${stage}` : ''}`),
  /** 返回更新后的这一条规则；没有维护权限时后端回 403，调用方按只读处理 */
  update: (code: string, input: RuleInput) =>
    api<Rule>(`/rules/${encodeURIComponent(code)}`, { method: 'PUT', json: input }),
  templates: async () => (await api<{ items: RuleTemplate[]; total: number }>('/rules/templates')).items,
  templateFromText: (body: { text: string; name?: string }) =>
    api<RuleTemplate>('/rules/templates/nl', { method: 'POST', json: body }),
}
