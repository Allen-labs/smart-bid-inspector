/** 用户、角色、权限、审计、双人复核、系统状态。字段按《接口与数据契约》2、3.1、3.2、3.9。 */

export type RoleCode = 'owner' | 'operator' | 'reviewer' | 'legal' | 'leader' | 'rule_maintainer' | 'admin' | 'guest'

export interface User {
  id: string
  username: string
  display_name: string
  role: RoleCode
  disabled: boolean
  created_at: string
  last_login_at: string | null
}

export interface UserCreate {
  username: string
  display_name: string
  password: string
  role: RoleCode
}

export interface UserUpdate {
  display_name?: string
  role?: RoleCode
  disabled?: boolean
  password?: string
}

export interface PermissionInfo {
  code: string
  label: string
}

export interface Role {
  code: RoleCode
  name: string
  description: string
  built_in: boolean
  permissions: string[]
}

export interface AuditLog {
  id: number
  at: string
  user_id: string | null
  username: string | null
  action: string
  action_label?: string
  object_type: string
  object_id: string
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  result: string
  ip: string | null
}

export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'applied'
export type ApprovalAction = 'regrade' | 'export_raw' | 'rule_change' | 'network_relax'

export interface Approval {
  id: string
  action_type: ApprovalAction
  object_type: string
  object_id: string
  payload: Record<string, unknown>
  status: ApprovalStatus
  requested_by: string
  requested_by_name?: string | null
  decided_by: string | null
  decided_by_name?: string | null
  decided_at: string | null
  note: string
  created_at: string
}

export interface SystemStatus {
  status: 'ok' | 'degraded' | 'down'
  version: string
  checks: Record<string, { status: string; detail: string; last_error?: string | null }>
  started_at: string | null
}

export interface SampleLoadResult {
  project_id: string
  run_ids: string[]
  demo_accounts: Array<{ username: string; display_name: string; role: RoleCode }>
}
