/** 助手问答的接口客户端。只负责把问题送出去、把回答带回来；助手不写任何业务数据。 */
import { ApiError, api, notifyUnauthorized, offlineError, parseError } from '@/lib/api'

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
  /** 整段问答。带 project_id 就把项目简况一起交给后端；带 conversation_id 就续写这段会话 */
  chat: (
    message: string,
    history: ChatTurn[],
    options?: { project_id?: string | null; conversation_id?: string | null },
  ) =>
    api<ChatReply>('/assistant/chat', {
      method: 'POST',
      json: { message, history, ...(options ?? {}) },
    }),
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

/** 工具的中文名：界面显示“查了知识库 3 条”这类痕迹，不暴露内部函数名。与后端登记的七个只读工具对齐 */
export const TOOL_LABEL: Record<string, string> = {
  read_project_clues: '项目线索',
  read_material_list: '材料清单',
  search_knowledge: '知识库',
  get_rule: '规则',
  read_entity_graph: '实体关系',
  web_search: '全网检索',
  read_web_page: '读取网页',
}

/* ───────── 流式问答：SSE 逐帧读，边到边显示 ───────── */

/** 流式问答的一帧。后端字段是下划线风格，这里统一转成前端习惯（camelCase） */
export type AssistantStreamEvent =
  | { type: 'delta'; text: string }
  | { type: 'tool'; name: string; label: string; status: 'start' | 'end'; detail?: string }
  | {
      type: 'done'
      conversationId: string
      messageId: string
      toolsUsed: { name: string; label: string; count: number }[]
    }
  | { type: 'error'; code: string; message: string }

/** 流式问答的入参：与整段接口同一套字段 */
export interface ChatStreamInput {
  message: string
  history: ChatTurn[]
  project_id?: string | null
  conversation_id?: string | null
}

interface SseFrame {
  event: string
  dataLines: string[]
}

function isAbort(reason: unknown): boolean {
  return reason instanceof Error && reason.name === 'AbortError'
}

/** 收完一帧就分发给界面。残缺的 JSON 直接丢弃：那多半是连接被掐断时的半行残渣 */
function emitFrame(frame: SseFrame, onEvent: (event: AssistantStreamEvent) => void): void {
  if (!frame.dataLines.length) return
  let payload: Record<string, unknown>
  try {
    payload = JSON.parse(frame.dataLines.join('\n')) as Record<string, unknown>
  } catch {
    return
  }
  switch (frame.event) {
    case 'delta':
      onEvent({ type: 'delta', text: typeof payload.text === 'string' ? payload.text : '' })
      break
    case 'tool':
      onEvent({
        type: 'tool',
        name: String(payload.name ?? ''),
        label: String(payload.label ?? ''),
        status: payload.status === 'end' ? 'end' : 'start',
        detail: payload.detail === undefined || payload.detail === null ? undefined : String(payload.detail),
      })
      break
    case 'done': {
      const used = Array.isArray(payload.tools_used) ? payload.tools_used : []
      onEvent({
        type: 'done',
        conversationId: String(payload.conversation_id ?? ''),
        messageId: String(payload.message_id ?? ''),
        toolsUsed: used.map((item) => {
          const tool = (item ?? {}) as Record<string, unknown>
          return { name: String(tool.name ?? ''), label: String(tool.label ?? ''), count: Number(tool.count) || 0 }
        }),
      })
      break
    }
    case 'error':
      onEvent({
        type: 'error',
        code: String(payload.code ?? 'ASSISTANT_STREAM_FAILED'),
        message: String(payload.message ?? '助手回答中断了，请稍后再试'),
      })
      break
    default:
      // 未知帧忽略：后端以后加新事件，旧页面不至于崩
      break
  }
}

/**
 * 流式问答：POST 一条 SSE 流，每帧通过 onEvent 交给界面。
 * 错误约定与 api() 一致：未登录回 401 结构化错误（会话失效才发跳登录的事件），断网回 NET_UNREACHABLE。
 * signal 用于用户点「停止」：中断后直接返回，不抛错。
 */
export async function chatStream(
  input: ChatStreamInput,
  handlers: { onEvent: (event: AssistantStreamEvent) => void },
  signal?: AbortSignal,
): Promise<void> {
  let response: Response
  try {
    response = await fetch('/api/assistant/chat/stream', {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: input.message,
        history: input.history,
        ...(input.project_id !== undefined ? { project_id: input.project_id } : {}),
        ...(input.conversation_id !== undefined ? { conversation_id: input.conversation_id } : {}),
      }),
      signal,
    })
  } catch (reason) {
    if (isAbort(reason)) return
    throw offlineError('/assistant/chat/stream')
  }
  if (!response.ok) {
    const error = await parseError(response)
    // 只有会话失效才跳登录页；改密码时“原密码不正确”也是 401，不能把人误踢回去
    if (response.status === 401 && error.code === 'AUTH_REQUIRED') notifyUnauthorized()
    throw error
  }
  if (!response.body) {
    throw new ApiError('NET_UNREACHABLE', '当前浏览器不支持流式回答，请刷新页面或换一个浏览器', 0, null, true)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const onEvent = handlers.onEvent
  let buffer = ''
  let frame: SseFrame | null = null

  const closeFrame = () => {
    if (frame) emitFrame(frame, onEvent)
    frame = null
  }
  const handleLine = (line: string) => {
    if (line === '') {
      closeFrame() // 空行是帧边界
      return
    }
    if (line.startsWith(':')) return // 心跳注释帧：只为保住连接，没有内容
    if (!frame) frame = { event: 'message', dataLines: [] }
    if (line.startsWith('event:')) {
      frame.event = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      // 按 SSE 规范去掉冒号后的一个空格；正文自身的空格不受影响
      frame.dataLines.push(line.slice(5).replace(/^ /, ''))
    }
  }

  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let newlineAt = buffer.indexOf('\n')
      while (newlineAt >= 0) {
        // CRLF 与 LF 都认：行尾的 \r 在这里剥掉
        handleLine(buffer.slice(0, newlineAt).replace(/\r$/, ''))
        buffer = buffer.slice(newlineAt + 1)
        newlineAt = buffer.indexOf('\n')
      }
    }
    buffer += decoder.decode()
    if (buffer) handleLine(buffer.replace(/\r$/, '')) // 最后一帧可能没等到空行就断流
    closeFrame()
  } catch (reason) {
    if (isAbort(reason)) return
    throw offlineError('/assistant/chat/stream')
  } finally {
    reader.cancel().catch(() => undefined)
  }
}
