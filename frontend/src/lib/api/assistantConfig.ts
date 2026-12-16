/**
 * 智能体配置：技能、MCP 服务、会话。
 * 技能是提示词扩展（真存库、真拼进系统提示词）；MCP 服务按 JSON-RPC 探测并列工具。
 */
import { api } from '@/lib/api'

export interface AssistantSkill {
  key: string
  name: string
  description: string
  prompt: string
  enabled: boolean
  builtin: boolean
  updated_at?: string | null
}

export interface McpTool {
  name: string
  description?: string
  enabled?: boolean
}

export interface McpServer {
  id: string
  name: string
  url: string
  transport: string
  enabled: boolean
  status: 'unchecked' | 'ok' | 'failed'
  status_detail: string | null
  tools: McpTool[]
  has_auth: boolean
  auth_masked: string
  created_by: string | null
  created_at: string | null
}

export interface ConversationSummary {
  id: string
  title: string
  project_id: string | null
  message_count: number
  updated_at: string | null
}

export interface ConversationMessage {
  role: 'user' | 'assistant'
  text: string
  tools: Array<{ tool: string; items: number }>
  at: string | null
}

export interface ConversationPage {
  items: ConversationSummary[]
  total: number
  page: number
  page_size: number
}

export const assistantConfigApi = {
  skills: async () => (await api<{ items: AssistantSkill[] }>('/assistant/skills')).items,
  createSkill: (body: { name: string; description?: string; prompt: string; enabled?: boolean }) =>
    api<AssistantSkill>('/assistant/skills', { method: 'POST', json: body }),
  updateSkill: (
    key: string,
    body: { enabled?: boolean; name?: string; description?: string; prompt?: string },
  ) => api<AssistantSkill>(`/assistant/skills/${encodeURIComponent(key)}`, { method: 'PUT', json: body }),

  servers: async () => (await api<{ items: McpServer[] }>('/assistant/mcp')).items,
  saveServer: (body: { id?: string; name: string; url: string; enabled: boolean; auth_header?: string }) =>
    api<McpServer>('/assistant/mcp', { method: 'POST', json: body }),
  removeServer: (id: string) => api<void>(`/assistant/mcp/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  probeServer: (id: string) =>
    api<{ ok: boolean; message: string; tools: McpTool[]; latency_ms: number }>(
      `/assistant/mcp/${encodeURIComponent(id)}/probe`,
      { method: 'POST' },
    ),

  conversations: (page = 1, pageSize = 20) =>
    api<ConversationPage>(`/assistant/conversations?page=${page}&page_size=${pageSize}`),
  conversation: async (id: string) =>
    (await api<{ id: string; messages: ConversationMessage[] }>(`/assistant/conversations/${encodeURIComponent(id)}`)).messages,
  removeConversation: (id: string) => api<void>(`/assistant/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' }),
}
