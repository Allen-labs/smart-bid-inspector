/**
 * 流式问答的状态内核：智能体页与右下角助手共用同一份。
 * 只负责把问题送出去、把逐字回答与工具轨迹收进来、可停止；不关心界面长什么样。
 * 会话编号由服务端在答完后发回，续问带着它就落进同一段会话（刷新后还在）。
 */
import { computed, ref, type Ref } from 'vue'

import { errorText } from '@/lib/api'
import { TOOL_LABEL, chatStream } from '@/lib/api/assistant'
import type { AssistantStreamEvent } from '@/lib/api/assistant'

/** 一次工具调用的轨迹：随流式回答逐条出现 */
export interface ChatToolTrace {
  name: string
  label: string
  status: 'start' | 'end'
  /** 开始时的入参一小段：展开可看查了什么 */
  argsDetail?: string
  /** 结束时返回的条数或一小段说明 */
  resultDetail?: string
  /** 这次调用客户端测到的耗时（毫秒）；进行中为 null */
  elapsedMs: number | null
  startedAt: number
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  text: string
  /** 还在逐字出现 */
  streaming?: boolean
  /** 这一轮没有答上来；原因看 errorNote */
  failed?: boolean
  errorNote?: string
  tools?: ChatToolTrace[]
  /** 答完后按工具汇总：调了哪个工具、几次 */
  toolsUsed?: Array<{ name: string; label: string; count: number }>
}

export interface ResumeTurn {
  role: 'user' | 'assistant'
  text: string
  tools?: Array<{ tool: string; items: number }>
}

export interface UseChatStreamOptions {
  /** 问答要带的项目上下文；用取值函数，随项目选择器变化 */
  projectId?: () => string | null
  /** 外部持有的会话编号：页面用它做历史会话切换 */
  conversationId?: Ref<string | null>
  /** 服务端确定会话编号后回给页面（刷新会话列表、记地址） */
  onConversationId?: (id: string) => void
  /** 随问随带的历史条数上限 */
  historyLimit?: number
}

export function useChatStream(options: UseChatStreamOptions = {}) {
  const messages = ref<ChatMessage[]>([])
  const sending = ref(false)
  const conversationId = options.conversationId ?? ref<string | null>(null)
  const lastError = ref<{ code: string; message: string } | null>(null)
  /** 请求发出去就被拒（后端 503：还没有可用的模型配置）——只有这种情况才算「未配置」；
   * 流中途的失败是另一次的事，只作为这轮消息的失败说明，不推翻芯片里的配置状态 */
  const unconfigured = ref(false)
  let controller: AbortController | null = null

  /** 模型服务还没配好：界面据此给出「去配置模型服务」的入口，而不是让人对着输入框干等 */
  const modelUnavailable = computed(() => unconfigured.value)

  function stop() {
    controller?.abort()
  }

  /** 停止后与新建会话时清场：没答完的半截话不留 */
  function reset() {
    stop()
    messages.value = []
    lastError.value = null
    unconfigured.value = false
  }

  /** 换到一段已有会话继续聊：先把手头的流停掉 */
  function resume(id: string, turns: ResumeTurn[]) {
    stop()
    conversationId.value = id
    lastError.value = null
    messages.value = turns.map((turn) => ({
      role: turn.role,
      text: turn.text,
      toolsUsed: turn.tools?.length
        ? turn.tools.map((item) => ({ name: item.tool, label: TOOL_LABEL[item.tool] ?? item.tool, count: item.items }))
        : undefined,
    }))
  }

  /** 工具轨迹：开始就加一行；结束就把同名最近一次「进行中」补完 */
  function mergeTool(reply: ChatMessage, event: Extract<AssistantStreamEvent, { type: 'tool' }>) {
    if (!reply.tools) reply.tools = []
    if (event.status === 'end') {
      const pending = [...reply.tools].reverse().find((item) => item.name === event.name && item.status === 'start')
      if (pending) {
        pending.status = 'end'
        pending.resultDetail = event.detail
        pending.elapsedMs = Date.now() - pending.startedAt
        return
      }
    }
    reply.tools.push({
      name: event.name,
      label: event.label || event.name,
      status: event.status,
      argsDetail: event.status === 'start' ? event.detail : undefined,
      resultDetail: event.status === 'end' ? event.detail : undefined,
      elapsedMs: null,
      startedAt: Date.now(),
    })
  }

  function applyEvent(reply: ChatMessage, event: AssistantStreamEvent) {
    if (event.type === 'delta') {
      reply.text += event.text
    } else if (event.type === 'tool') {
      mergeTool(reply, event)
    } else if (event.type === 'done') {
      if (event.conversationId) {
        conversationId.value = event.conversationId
        options.onConversationId?.(event.conversationId)
      }
      if (event.toolsUsed.length) reply.toolsUsed = event.toolsUsed
    } else {
      // 流中途的失败：半截话保留，下面给出能懂的原因
      lastError.value = { code: event.code, message: event.message }
      reply.failed = true
      reply.errorNote = event.message
    }
  }

  async function send(raw: string) {
    const content = raw.trim()
    if (!content || sending.value) return
    lastError.value = null
    unconfigured.value = false
    messages.value.push({ role: 'user', text: content })
    const reply: ChatMessage = { role: 'assistant', text: '', streaming: true, tools: [] }
    messages.value.push(reply)
    sending.value = true
    controller = new AbortController()
    const history = messages.value
      .filter((item) => !item.failed && !item.streaming && item.text)
      .slice(-(options.historyLimit ?? 8))
      .map((item) => ({ role: item.role, text: item.text }))
    try {
      await chatStream(
        {
          message: content,
          history,
          project_id: options.projectId?.() ?? null,
          conversation_id: conversationId.value ?? null,
        },
        { onEvent: (event) => applyEvent(reply, event) },
        controller.signal,
      )
    } catch (reason) {
      // 发出请求就失败（断网、模型没配好）：这里给能懂的一句话
      const code = (reason as { code?: string }).code ?? 'NET_UNREACHABLE'
      lastError.value = { code, message: errorText(reason) }
      if (code === 'ASSISTANT_UNAVAILABLE') unconfigured.value = true
      reply.failed = true
      reply.errorNote = errorText(reason)
    } finally {
      reply.streaming = false
      sending.value = false
      controller = null
      if (!reply.tools?.length) delete reply.tools
      // 一个字没答、也没可说的原因的空壳不留在记录里
      const index = messages.value.indexOf(reply)
      if (index >= 0 && !reply.text && !reply.failed) messages.value.splice(index, 1)
    }
  }

  return { messages, sending, conversationId, lastError, modelUnavailable, send, stop, reset, resume }
}
