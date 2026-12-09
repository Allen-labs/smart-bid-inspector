/** 请求的小工具：查询串与 multipart 请求。所有领域的接口客户端共用，不依赖任何一个领域。 */
import { notifyUnauthorized, offlineError, parseError } from '@/lib/api'

/** 把参数拼成查询串；空值不参与，地址栏保持干净。 */
export function query(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

/** multipart 请求：材料上传之外的所有带文件请求（知识库导入、快照导入、存证上传）都走这里。
 * 不设 Content-Type，让浏览器自己带边界；错误结构与 lib/api.ts 完全一致。 */
export async function formRequest<T>(path: string, method: 'POST' | 'PUT', form: FormData): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, { method, body: form, headers: { Accept: 'application/json' } })
  } catch {
    throw offlineError(path)
  }
  if (response.status === 204) {
    return undefined as T
  }
  if (response.status === 401) {
    notifyUnauthorized()
  }
  if (!response.ok) {
    throw await parseError(response)
  }
  return (await response.json()) as T
}
