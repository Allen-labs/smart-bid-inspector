/**
 * 智能体入口的桥：任何一个页面都能用它把右下角的智能体叫出来，并带上当前的项目、问题与正在看的对象。
 * 页面不直接依赖悬浮框的内部状态，只发一个请求；悬浮框收到后打开面板、切到对应的项目会话并发问。
 */
export interface AssistantContext {
  /** 正在看的对象：一条线索、一个关联组、一项特征、一次分析 */
  kind: 'clue' | 'group' | 'trait' | 'document' | 'rule' | 'run'
  id: string
  label: string
}

export interface AssistantRequest {
  /** 在哪个项目的上下文里问；空表示不限定项目 */
  projectId?: string | null
  /** 带过去的问题；不给就只是打开面板 */
  question?: string
  /** 正在看的对象 */
  context?: AssistantContext
}

const EVENT = 'sbi:assistant'

export function openAssistant(request: AssistantRequest = {}): void {
  window.dispatchEvent(new CustomEvent<AssistantRequest>(EVENT, { detail: request }))
}

/** 订阅智能体请求；返回取消订阅的函数 */
export function onAssistant(handler: (request: AssistantRequest) => void): () => void {
  const listener = (event: Event): void => handler((event as CustomEvent<AssistantRequest>).detail ?? {})
  window.addEventListener(EVENT, listener)
  return () => window.removeEventListener(EVENT, listener)
}
