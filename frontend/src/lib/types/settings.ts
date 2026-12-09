/**
 * 配置页的数据契约。配置回答：人员、通知、审计与系统怎么管。
 * 分区：分组与权限、通知、审计记录、系统状态。数据本轮来自假数据夹具，操作落在内存里。
 */

/** 角色收敛为四类：管理员、经办人、复核人、领导 */
export type SettingsRole = 'admin' | 'operator' | 'reviewer' | 'leader'

export const SETTINGS_ROLES: SettingsRole[] = ['admin', 'operator', 'reviewer', 'leader']

export const ROLE_NAME: Record<SettingsRole, string> = {
  admin: '管理员',
  operator: '经办人',
  reviewer: '复核人',
  leader: '领导',
}

/** 账号状态：启用 / 已停用 */
export type AccountStatus = 'active' | 'disabled'

export const ACCOUNT_STATUS_NAME: Record<AccountStatus, string> = {
  active: '启用',
  disabled: '已停用',
}

/** 一个账号：显示名 + 登录名 + 角色 + 所属分组。显示名可配置，界面上不出现真实姓名之外的个人信息。 */
export interface Account {
  id: string
  display_name: string
  username: string
  role: SettingsRole
  /** 所属分组；管理员不属于任何项目分组 */
  group_ids: string[]
  status: AccountStatus
  joined_at: string
}

export interface CreateAccountInput {
  display_name: string
  username: string
  role: SettingsRole
  group_ids: string[]
  password: string
}

export interface UpdateAccountInput {
  display_name?: string
  role?: SettingsRole
  status?: AccountStatus
  password?: string
}

/** 分组：每组几个人、能看到几个项目，成员表随选中的分组变化。 */
export interface AccountGroup {
  id: string
  name: string
  project_count: number
}

/** 角色能做什么：权限按分组，一起处理，没有逐级审批。 */
export interface RoleCapability {
  key: string
  label: string
  /** 四种角色各自能不能做 */
  roles: Record<SettingsRole, boolean>
}

export interface PermissionsBoard {
  roles: SettingsRole[]
  capabilities: RoleCapability[]
}

/** 站内通知：本期只保留站内一种渠道。一条规则说清什么事通知谁。 */
export interface NotificationRule {
  id: string
  /** 什么事 */
  event: string
  /** 通知谁 */
  audience: string
  /** 一句补充说明 */
  detail: string
  enabled: boolean
}

/** 审计记录：谁、在什么时候、对哪个对象做了什么、结果如何。动作直接写人话，不出现操作码。 */
export type AuditOutcome = '成功' | '未成功' | '已拒绝'

export interface AuditEntry {
  id: string
  at: string
  actor: string
  action: string
  target: string
  outcome: AuditOutcome
  /** 操作类型，供筛选：登录与账号、项目与分析、线索与复核、报告、规则库、检索平台、系统配置 */
  group: AuditGroup
}

export type AuditGroup =
  | '登录与账号'
  | '项目与分析'
  | '线索与复核'
  | '报告'
  | '规则库'
  | '检索平台'
  | '系统配置'

export const AUDIT_GROUPS: AuditGroup[] = [
  '登录与账号',
  '项目与分析',
  '线索与复核',
  '报告',
  '规则库',
  '检索平台',
  '系统配置',
]

/** 系统状态：哪项可用、影响什么。技术细节单独放在高级折叠区。 */
export type SystemItemStatus = 'ok' | 'degraded' | 'down'

export interface SystemItem {
  key: string
  name: string
  status: SystemItemStatus
  /** 一句现状 */
  note: string
  /** 这个状态影响什么 */
  impact: string
}

export interface SystemAdvancedRow {
  label: string
  value: string
}

export interface SystemBoard {
  items: SystemItem[]
  /** 最近一次备份的时间 */
  last_backup_at: string | null
  advanced: SystemAdvancedRow[]
}

/** 配置页的数据源。读给页面，写落在内存里。 */
export interface SettingsSourceApi {
  getWorkspace(): Promise<{ groups: AccountGroup[]; accounts: Account[]; permissions: PermissionsBoard }>
  createAccount(input: CreateAccountInput): Promise<Account>
  updateAccount(id: string, input: UpdateAccountInput): Promise<Account>
  getNotifications(): Promise<NotificationRule[]>
  setNotification(id: string, enabled: boolean): Promise<void>
  getAudit(): Promise<AuditEntry[]>
  getSystem(): Promise<SystemBoard>
  runBackup(): Promise<string>
}
