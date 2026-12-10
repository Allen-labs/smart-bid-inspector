/** 后端统一返回的错误结构：{code, message, detail, retryable}。 */

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status = 0,
    public detail: unknown = null,
    public retryable = false,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

/** 连不上后端时给出的错误：说清楚能做什么，不把命令和路径甩给业务人员。每次请求各自生成，便于定位。 */
export function offlineError(_what = ''): ApiError {
  return new ApiError(
    'NET_UNREACHABLE',
    '连不上后端服务，慧眼识标可能还没有启动或正在启动',
    0,
    '刚启动时数据库恢复大约需要一分钟，请稍后再试',
    true,
  )
}

/** 给技术支持看的启动方法：只放进折叠的“技术说明”里，不进正文提示。 */
export const START_HINT = '双击 scripts 目录下的 start 脚本，或在工程目录执行 python scripts/start.py。'

/** 会话失效或尚未登录：发一个全局事件，路由收到后跳到登录页。 */
export const UNAUTHORIZED_EVENT = 'inspector:unauthorized'

export function notifyUnauthorized(): void {
  window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT))
}

function toDetail(raw: unknown): unknown {
  if (Array.isArray(raw)) {
    // 参数校验错误是字符串数组；对象数组只留字段名与原因
    return raw.map((item) =>
      item && typeof item === 'object' ? `${(item as { loc?: unknown[] }).loc?.join('.') ?? ''} ${(item as { msg?: string }).msg ?? ''}`.trim() : String(item),
    )
  }
  return raw
}

type ErrorBody = { code?: string; message?: string; detail?: unknown; retryable?: boolean }

export function apiErrorFrom(status: number, body: ErrorBody | null): ApiError {
  const fallback =
    status >= 500 ? '服务内部错误，请稍后重试；如反复出现，请联系系统管理员查看服务日志' : '请求失败，请稍后重试'
  return new ApiError(
    body?.code ?? `HTTP_${status}`,
    body?.message ?? fallback,
    status,
    toDetail(body?.detail),
    body?.retryable ?? status >= 500,
  )
}

export async function parseError(response: Response): Promise<ApiError> {
  let body: ErrorBody | null = null
  try {
    body = await response.json()
  } catch {
    body = null
  }
  return apiErrorFrom(response.status, body)
}

type Options = Omit<RequestInit, 'body'> & { json?: unknown }

export async function api<T>(path: string, { json, headers, ...rest }: Options = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      ...rest,
      headers: { Accept: 'application/json', ...(json !== undefined ? { 'Content-Type': 'application/json' } : {}), ...headers },
      body: json !== undefined ? JSON.stringify(json) : undefined,
    })
  } catch {
    throw offlineError(path)
  }
  if (response.status === 204) {
    return undefined as T
  }
  if (!response.ok) {
    const error = await parseError(response)
    // 只有会话失效（AUTH_REQUIRED）才跳登录页；改密码时“原密码不正确”也是 401，
    // 不能因为输错一次旧密码就把人踢回登录页。
    if (response.status === 401 && error.code === 'AUTH_REQUIRED') notifyUnauthorized()
    throw error
  }  return (await response.json()) as T
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = Array.isArray(error.detail) ? error.detail.join('；') : typeof error.detail === 'string' ? error.detail : ''
    return detail && detail !== error.message ? `${error.message}（${detail}）` : error.message
  }
  return error instanceof Error ? error.message : '未知错误'
}

/** 404 要单独识别：资源不存在时页面应给出空态，而不是一条红色错误。 */
export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404
}
