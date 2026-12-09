/**
 * 模型服务接口：按配置组（profile）管理。
 * 一组 = 多个提供方 + 每个提供方多个模型 + 本组路由与限流。
 * 密钥永不回显：接口只回“是否已配 + 末四位”。
 */
import { api } from '@/lib/api'

export interface ModelInfo {
  id: string
  remote_name: string
  context_tokens?: number | null
  supports?: Record<string, boolean>
}

export interface ModelProvider {
  name: string
  type: string
  base_url: string
  enabled: boolean
  priority?: number | null
  timeout_s?: number | null
  max_retries?: number | null
  rate_limit_rpm?: number | null
  api_key_env?: string | null
  api_key_configured: boolean
  api_key_masked: string
  models: ModelInfo[]
}

export interface ProfileBrief {
  name: string
  label: string
  description: string
  active: boolean
}

export interface ModelSettings {
  name: string
  label: string
  description: string
  active: boolean
  providers: ModelProvider[]
  routing: Record<string, string[]>
  calls: { timeout_s?: number | null; max_retries?: number | null; retry_backoff_s?: number | null }
  rate_limit_rpm?: number | null
  tools: { enabled?: boolean; max_rounds?: number }
  config_path: string
  profiles: ProfileBrief[]
}

export interface ProviderUpdate {
  base_url?: string
  enabled?: boolean
  model_remote_name?: string
  api_key?: string
  timeout_s?: number
  max_retries?: number
}

export interface ProviderCreate {
  name: string
  base_url: string
  model_remote_name: string
  api_key?: string
  enabled?: boolean
}

export interface ModelProbe {
  ok: boolean
  message: string
  latency_ms?: number
  model?: string
}

export const modelsApi = {
  get: (profile?: string) => api<ModelSettings>(`/models${profile ? `?profile=${encodeURIComponent(profile)}` : ''}`),
  createProfile: (body: { name: string; label: string; description?: string }) =>
    api<ModelSettings>('/models/profiles', { method: 'POST', json: body }),
  activateProfile: (name: string) =>
    api<ModelSettings>(`/models/profiles/${encodeURIComponent(name)}/activate`, { method: 'POST' }),
  deleteProfile: (name: string) => api<void>(`/models/profiles/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  addProvider: (body: ProviderCreate) => api<ModelSettings>('/models/providers', { method: 'POST', json: body }),
  updateProvider: (name: string, body: ProviderUpdate) =>
    api<ModelSettings>(`/models/providers/${encodeURIComponent(name)}`, { method: 'PUT', json: body }),
  removeProvider: (name: string, profile?: string) =>
    api<void>(`/models/providers/${encodeURIComponent(name)}${profile ? `?profile=${encodeURIComponent(profile)}` : ''}`, {
      method: 'DELETE',
    }),
  probe: (profile?: string, provider?: string) =>
    api<ModelProbe>('/models/probe', { method: 'POST', json: { profile: profile ?? null, provider: provider ?? null } }),
}
