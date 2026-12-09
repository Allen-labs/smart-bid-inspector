/** 认证、用户、角色、双人复核、审计、系统状态的接口客户端。归管理组维护。 */
import { api } from '@/lib/api'
import { query } from '@/lib/api/http'
import type {
  Approval,
  AuditLog,
  Page,
  PermissionInfo,
  ProjectMember,
  Role,
  RoleCode,
  SampleLoadResult,
  SystemStatus,
  User,
  UserCreate,
  UserUpdate,
} from '@/lib/types'

export interface AuthStateResponse {
  initialized: boolean
  user: {
    id: string
    username: string
    display_name: string
    role: RoleCode
    role_name?: string
    permissions: string[]
    masked?: boolean
  } | null
  demo_accounts: Array<{ username: string; display_name: string; role: RoleCode }>
}

export const authApi = {
  state: () => api<AuthStateResponse>('/auth/state'),
  setup: (body: { username: string; display_name: string; password: string }) =>
    api<AuthStateResponse>('/auth/setup', { method: 'POST', json: body }),
  login: (body: { username: string; password: string }) => api<void>('/auth/login', { method: 'POST', json: body }),
  logout: () => api<void>('/auth/logout', { method: 'POST' }),
  me: () => api<AuthStateResponse['user']>('/auth/me'),
  updateMe: (body: { display_name?: string; old_password?: string; new_password?: string }) =>
    api<AuthStateResponse['user']>('/auth/me', { method: 'PUT', json: body }),
}

export const usersApi = {
  list: () => api<Page<User>>('/users'),
  create: (body: UserCreate) => api<User>('/users', { method: 'POST', json: body }),
  update: (id: string, body: UserUpdate) => api<User>(`/users/${id}`, { method: 'PUT', json: body }),
}

export const rolesApi = {
  list: () => api<Array<Role & { permission_labels: PermissionInfo[] }>>('/roles'),
  update: (code: string, permissions: string[]) =>
    api<Role>(`/roles/${code}/permissions`, { method: 'PUT', json: { permissions } }),
}

export const approvalsApi = {
  list: (status?: string) => api<Page<Approval>>(`/approvals${query({ status })}`),
  submit: (body: { action_type: string; object_type: string; object_id: string; payload: Record<string, unknown> }) =>
    api<Approval>('/approvals', { method: 'POST', json: body }),
  decide: (id: string, body: { decision: 'approve' | 'reject'; note: string }) =>
    api<Approval>(`/approvals/${id}/approve`, { method: 'POST', json: body }),
}

export const auditApi = {
  list: (params: { user_id?: string; action?: string; object_type?: string; object_id?: string; from?: string; to?: string; page?: number } = {}) =>
    api<Page<AuditLog>>(`/audit${query(params)}`),
}

export const projectMembersApi = {
  /** 后端返回 { items, total }，不是裸数组 */
  list: (projectId: string) => api<Page<ProjectMember>>(`/projects/${projectId}/members`),
}

export const systemApi = {
  status: () => api<SystemStatus>('/system/status'),
  backup: () => api<{ file_name: string; size: number }>('/system/backup', { method: 'POST' }),
  logs: (date?: string) => api<{ lines: string[] }>(`/system/logs${query({ date })}`),
  resetDemo: () => api<SampleLoadResult>('/admin/reset-demo', { method: 'POST' }),
}
