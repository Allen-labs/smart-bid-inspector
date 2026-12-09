/**
 * 配置页的数据源：读假数据夹具，写落在内存里。
 * 每一次写操作都追加一条审计记录，审计分区里马上能看到。
 */
import {
  ACCOUNTS,
  AUDIT_ENTRIES,
  GROUPS,
  NOTIFICATION_RULES,
  PERMISSIONS_BOARD,
  SYSTEM_BOARD,
} from '@/fixtures/settings'
import { useAuth } from '@/composables/useAuth'
import type { Account } from '@/lib/types/settings'
import type { AuditEntry, SettingsSourceApi } from '@/lib/types/settings'

const cloneAccounts = (): Account[] => structuredClone(ACCOUNTS)

const state = {
  accounts: cloneAccounts(),
  notifications: structuredClone(NOTIFICATION_RULES),
  audit: structuredClone(AUDIT_ENTRIES),
  system: structuredClone(SYSTEM_BOARD),
}

let seq = 0
const nextId = (prefix: string) => `${prefix}-${Date.now()}-${seq++}`

/** 当前操作人：登录体系里有登录账号时用它的显示名，否则记系统管理员。 */
function currentActor(): string {
  try {
    const user = useAuth().user.value
    if (user) return user.role === 'admin' ? '系统管理员' : user.display_name || user.username
  } catch {
    /* 不在组件环境里时按系统管理员记 */
  }
  return '系统管理员'
}

function appendAudit(action: string, target: string, group: AuditEntry['group'], outcome: AuditEntry['outcome'] = '成功'): void {
  state.audit.unshift({
    id: nextId('ad'),
    at: new Date().toISOString(),
    actor: currentActor(),
    action,
    target,
    outcome,
    group,
  })
}

const findAccount = (id: string): Account => {
  const account = state.accounts.find((item) => item.id === id)
  if (!account) throw new Error('没有这个账号')
  return account
}

export const settingsSource: SettingsSourceApi = {
  async getWorkspace() {
    return {
      groups: structuredClone(GROUPS),
      accounts: cloneAccounts(),
      permissions: structuredClone(PERMISSIONS_BOARD),
    }
  },

  async createAccount(input) {
    const username = input.username.trim()
    if (state.accounts.some((item) => item.username === username)) {
      throw new Error('这个登录名已经被占用，换一个再建。')
    }
    const account: Account = {
      id: nextId('acc'),
      display_name: input.display_name.trim(),
      username,
      role: input.role,
      group_ids: [...input.group_ids],
      status: 'active',
      joined_at: new Date().toISOString(),
    }
    state.accounts.unshift(account)
    appendAudit('新建用户', account.display_name, '登录与账号')
    return structuredClone(account)
  },

  async updateAccount(id, input) {
    const account = findAccount(id)
    const changes: string[] = []
    if (input.display_name !== undefined && input.display_name.trim() !== account.display_name) {
      changes.push('改显示名')
      account.display_name = input.display_name.trim()
    }
    if (input.role !== undefined && input.role !== account.role) {
      changes.push('改角色')
      account.role = input.role
    }
    if (input.status !== undefined && input.status !== account.status) {
      changes.push(input.status === 'disabled' ? '停用账号' : '启用账号')
      account.status = input.status
    }
    if (input.password !== undefined) {
      changes.push('重置密码')
    }
    if (!changes.length) return structuredClone(account)
    appendAudit(changes.join('；'), account.display_name, '登录与账号')
    return structuredClone(account)
  },

  async getNotifications() {
    return structuredClone(state.notifications)
  },

  async setNotification(id, enabled) {
    const rule = state.notifications.find((item) => item.id === id)
    if (!rule) throw new Error('没有这条通知')
    if (rule.enabled === enabled) return
    rule.enabled = enabled
    appendAudit('修改通知', `站内通知 · ${rule.event}`, '系统配置')
  },

  async getAudit() {
    return structuredClone(state.audit)
  },

  async getSystem() {
    return structuredClone(state.system)
  },

  async runBackup() {
    // 备份要花一点时间，让页面上的进行状态看得见
    await new Promise((resolve) => setTimeout(resolve, 900))
    const at = new Date().toISOString()
    state.system.last_backup_at = at
    appendAudit('手动备份', '全系统备份', '系统配置')
    return at
  },
}
