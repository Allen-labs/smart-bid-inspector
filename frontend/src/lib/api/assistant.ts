/** 助手问答的接口客户端。只负责把问题送出去、把回答带回来；助手不写任何业务数据。 */
import { api } from '@/lib/api'

export interface ChatTurn {
  role: 'user' | 'assistant'
  text: string
}

export interface ChatAction {
  label: string
  to: string
}

export interface ChatToolUse {
  /** 本轮真调用过的只读工具 */
  tool: string
  /** 这个工具返回了几条 */
  items: number
  duration_ms: number
}

export interface ChatReply {
  /** 回答正文：现在是一段纯文本；结构化的“结论/事实/推断/建议”分段由前端识别后呈现 */
  text: string
  actions: ChatAction[]
  /** 这一轮查过什么；空数组表示没有调工具，回答只依据提示词里的项目简况 */
  tools?: ChatToolUse[]
}

export const assistantApi = {
  chat: (message: string, history: ChatTurn[]) =>
    api<ChatReply>('/assistant/chat', { method: 'POST', json: { message, history } }),
}

/** 后端返回的入口名是旧导航的叫法，前端按现在的导航统一显示 */
const ACTION_LABEL: Record<string, string> = {
  '/projects/new': '新建项目',
  '/new': '新建项目',
  '/projects': '项目',
  '/knowledge': '知识库',
  '/rules': '规则库',
  '/retrieval': '检索平台',
  '/agent': '智能体',
  '/': '总览',
}

/** 入口标签以现在的导航为准；后端给了新地址时按原样显示 */
export function actionLabel(action: ChatAction): string {
  return ACTION_LABEL[action.to] ?? action.label
}

/* ───────── 分析策略：真的影响下一次分析 ───────── */

export interface AnalysisPolicy {
  low_confidence_only: boolean
  statutory_always: boolean
  max_per_run: number
  temperature: number
  updated_by?: string | null
  updated_at?: string | null
}

export const analysisPolicyApi = {
  get: () => api<AnalysisPolicy>('/analysis/policy'),
  save: (body: AnalysisPolicy) => api<AnalysisPolicy>('/analysis/policy', { method: 'PUT', json: body }),
}

/** 工具的中文名：界面显示“查了知识库 3 条”这类痕迹，不暴露内部函数名 */
export const TOOL_LABEL: Record<string, string> = {
  read_project_clues: '项目线索',
  read_material_list: '材料清单',
  search_knowledge: '知识库',
  get_rule: '规则',
}
