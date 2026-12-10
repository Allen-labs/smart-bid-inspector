/** 全网检索的数据形状：检索能力现在的样子、一次检索的结果、按投标人检索的结果。 */

/** 一个检索源：能用，或者写明为什么不能用 */
export interface WebSearchSource {
  kind: string
  name: string
  enabled: boolean
  /** 不可用时的原因；可用时为空串 */
  reason: string
}

export interface WebSearchStatus {
  /** 联网网关：离线时任何检索源都不出网 */
  gateway: { mode: string; label: string; allowed: boolean }
  backends: WebSearchSource[]
  /** 现在能不能真的检索一次 */
  available: boolean
}

export interface WebSearchHit {
  title: string
  url: string
  snippet: string
  site: string | null
  published: string | null
}

export interface WebSearchReply {
  ok: boolean
  backend: string | null
  hits: WebSearchHit[]
  error: string | null
  reason: string | null
  checked_at: string
}

export interface WebLookupItem {
  bidder_id: string
  bidder_name: string
  ok: boolean
  hits: WebSearchHit[]
  error: string
}

export interface WebLookupReply {
  checked_at: string
  backend: string
  items: WebLookupItem[]
}
