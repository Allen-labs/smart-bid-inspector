/**
 * 配置页的数据源：全部走真实接口，没有内存假数据。
 *
 * 接口对应：
 * - 账号与角色：GET/POST/PUT /api/users、GET /api/roles
 * - 审计：GET /api/audit
 * - 通知渠道：GET/PUT /api/notifications/channels
 * - 系统状态：GET /api/system/status、POST /api/system/backup
 *
 * 界面上的“分组”不是后端的组织架构（后端没有这个表），而是按角色分工：
 * 管理员、领导、复核人、经办人各自几个人、能做什么。不虚构分组与项目数。
 */
import { api } from '@/lib/api'
import type {
  Account,
  AccountGroup,
  AuditEntry,
  AuditGroup,
  NotificationRule,
  SettingsRole,
  SettingsSourceApi,
} from '@/lib/types/settings'
import { ROLE_NAME, SETTINGS_ROLES } from '@/lib/types/settings'

/** 后端有八个角色：配置页归到四类里呈现，权限仍以服务端为准 */
const ROLE_MAP: Record<string, SettingsRole> = {
  admin: 'admin',
  leader: 'leader',
  reviewer: 'reviewer',
  operator: 'operator',
}
const normalizeRole = (code: string): SettingsRole => ROLE_MAP[code] ?? 'operator'

interface RawUser {
  id: string
  username: string
  display_name: string
  role: string
  disabled: boolean
  created_at: string
}

const toAccount = (row: RawUser): Account => ({
  id: row.id,
  display_name: row.display_name,
  username: row.username,
  role: normalizeRole(row.role),
  group_ids: [normalizeRole(row.role)],
  status: row.disabled ? 'disabled' : 'active',
  joined_at: row.created_at,
})

/** 审计动作码翻成人话，界面上不出现操作码 */
const ACTION_TEXT: Record<string, { text: string; group: AuditGroup }> = {
  'user.create': { text: '新建账号', group: '登录与账号' },
  'user.update': { text: '修改账号', group: '登录与账号' },
  'auth.login': { text: '登录', group: '登录与账号' },
  'auth.logout': { text: '退出登录', group: '登录与账号' },
  'auth.session_revoke': { text: '结束会话', group: '登录与账号' },
  'auth.setup': { text: '创建首个管理员', group: '登录与账号' },
  'project.create': { text: '新建项目', group: '项目与分析' },
  'project.update': { text: '修改项目', group: '项目与分析' },
  'project.delete': { text: '删除项目', group: '项目与分析' },
  'run.start': { text: '开始分析', group: '项目与分析' },
  'run.cancel': { text: '取消分析', group: '项目与分析' },
  'finding.review': { text: '复核线索', group: '线索与复核' },
  'finding.regrade': { text: '调整等级', group: '线索与复核' },
  'report.export': { text: '导出报告', group: '报告' },
  'knowledge.create': { text: '新建知识条目', group: '规则库' },
  'knowledge.update': { text: '修改知识条目', group: '规则库' },
  'knowledge.publish': { text: '发布知识条目', group: '规则库' },
  'knowledge.rule_update': { text: '调整规则', group: '规则库' },
  'refresh_plan.update': { text: '修改刷新计划', group: '检索平台' },
  'refresh_plan.delete': { text: '删除刷新计划', group: '检索平台' },
  'refresh_plan.run': { text: '执行刷新', group: '检索平台' },
  'credential.create': { text: '录入凭据', group: '检索平台' },
  'credential.update': { text: '修改凭据', group: '检索平台' },
  'assistant.chat': { text: '向智能体提问', group: '系统配置' },
}

const GROUP_FALLBACK: Array<[string, AuditGroup]> = [
  ['auth', '登录与账号'],
  ['user', '登录与账号'],
  ['project', '项目与分析'],
  ['run', '项目与分析'],
  ['material', '项目与分析'],
  ['finding', '线索与复核'],
  ['report', '报告'],
  ['knowledge', '规则库'],
  ['rule', '规则库'],
  ['refresh', '检索平台'],
  ['credential', '检索平台'],
  ['verifier', '检索平台'],
  ['notification', '系统配置'],
  ['system', '系统配置'],
]

function auditGroup(action: string): AuditGroup {
  const known = ACTION_TEXT[action]
  if (known) return known.group
  const hit = GROUP_FALLBACK.find(([prefix]) => action.startsWith(prefix))
  return hit ? hit[1] : '系统配置'
}

interface RawAudit {
  id: string
  at: string
  username: string | null
  action: string
  object_type: string | null
  object_id: string | null
  result: string
  after: Record<string, unknown> | null
}

const OUTCOME: Record<string, AuditEntry['outcome']> = {
  success: '成功',
  failed: '未成功',
  failed_validation: '未成功',
  denied: '已拒绝',
  pending_approval: '成功',
}

/** 对象类型翻成人话；登录、退出这类没有具体对象的动作留空，不把英文类型名摆到界面上 */
const OBJECT_TYPE: Record<string, string> = {
  project: '项目',
  run: '分析',
  finding: '线索',
  user: '账号',
  role: '角色',
  knowledge_item: '知识条目',
  refresh_plan: '刷新计划',
  credential: '凭据',
  document: '材料',
  bidder: '投标人',
  conversation: '对话',
}

const NO_OBJECT_ACTIONS = new Set(['auth.login', 'auth.logout', 'auth.setup', 'assistant.chat'])

const toAudit = (row: RawAudit): AuditEntry => {
  const after = row.after ?? {}
  const named = after.title || after.username || after.name
  const fallback = row.object_type ? (OBJECT_TYPE[row.object_type] ?? '') : ''
  const target = NO_OBJECT_ACTIONS.has(row.action) ? '' : String(named || fallback || '')
  return {
    id: row.id,
    at: row.at,
    actor: row.username || '系统',
    action: ACTION_TEXT[row.action]?.text ?? '系统操作',
    target: target.slice(0, 60),
    outcome: OUTCOME[row.result] ?? '成功',
    group: auditGroup(row.action),
  }
}

interface RawChannel {
  id: string
  kind: string
  name: string
  enabled: boolean
}

const CHANNEL_META: Record<string, { event: string; audience: string; detail: string }> = {
  in_app: { event: '分析完成与需要复核时', audience: '经办人与复核人', detail: '站内通知始终开启，不能关闭。' },
  email: { event: '分析完成与需要复核时', audience: '配置的收件人', detail: '用邮件把结论与链接发给相关人。' },
  bot: { event: '分析完成与需要复核时', audience: '配置的群', detail: '飞书、企业微信、钉钉群机器人。' },
  webhook: { event: '分析完成与需要复核时', audience: '下游系统', detail: '把事件推给你自己的系统。' },
}

interface RawCheck {
  status: string
  detail?: string | null
}

const SYSTEM_META: Record<string, { name: string; impact: string }> = {
  database: { name: '数据库', impact: '不可用时无法读写项目与分析结果' },
  pgvector: { name: '语义检索', impact: '不可用时知识检索只走关键词，仍可查到条文' },
  disk: { name: '磁盘空间', impact: '空间不足时不能再上传材料' },
  llm: { name: '模型服务', impact: '未配置或不可用时只做规则分析，不出模型意见' },
  embedding: { name: '语义向量', impact: '不可用时新入库的条文暂时只能按关键词检索' },
  ocr: { name: '扫描件识别', impact: '不可用时扫描版 PDF 解析不出文字' },
}

/** 审计分区里给筛选用的选项 */
export const SETTINGS_AUDIT_GROUPS: AuditGroup[] = [
  '登录与账号',
  '项目与分析',
  '线索与复核',
  '报告',
  '规则库',
  '检索平台',
  '系统配置',
]

export const settingsSource: SettingsSourceApi = {
  async getWorkspace() {
    const users = (await api<{ items: RawUser[] }>('/users')).items
    const roles = (
      await api<{ items: Array<{ code: string; name: string; permissions: Array<{ code: string; name: string }> }> }>(
        '/roles',
      )
    ).items
    const groups: AccountGroup[] = SETTINGS_ROLES.map((role) => ({ id: role, name: ROLE_NAME[role], project_count: 0 }))
    // 角色能做什么：以服务端权限点为准，按四类角色列出各自有没有这一项
    const capabilities = new Map<string, { label: string; roles: Record<SettingsRole, boolean> }>()
    for (const role of roles) {
      const normalized = normalizeRole(role.code)
      for (const permission of role.permissions) {
        const entry = capabilities.get(permission.code) ?? {
          label: permission.name,
          roles: { admin: false, operator: false, reviewer: false, leader: false },
        }
        entry.roles[normalized] = true
        capabilities.set(permission.code, entry)
      }
    }
    return {
      groups,
      accounts: users.map(toAccount),
      permissions: {
        roles: SETTINGS_ROLES,
        capabilities: [...capabilities].map(([key, value]) => ({ key, label: value.label, roles: value.roles })),
      },
    }
  },

  async createAccount(input) {
    const created = await api<RawUser>('/users', {
      method: 'POST',
      json: {
        username: input.username.trim(),
        display_name: input.display_name.trim(),
        password: input.password,
        role: input.role,
      },
    })
    return toAccount(created)
  },

  async updateAccount(id, input) {
    const body: Record<string, unknown> = {}
    if (input.display_name !== undefined) body.display_name = input.display_name.trim()
    if (input.role !== undefined) body.role = input.role
    if (input.status !== undefined) body.disabled = input.status === 'disabled'
    if (input.password !== undefined) body.password = input.password
    const updated = await api<RawUser>(`/users/${id}`, { method: 'PUT', json: body })
    return toAccount(updated)
  },

  async getNotifications(): Promise<NotificationRule[]> {
    const channels = await api<RawChannel[]>('/notifications/channels')
    return channels.map((channel) => {
      const meta = CHANNEL_META[channel.kind] ?? { event: '分析完成时', audience: '相关人', detail: '' }
      return {
        id: channel.id,
        event: `${channel.name} · ${meta.event}`,
        audience: meta.audience,
        detail: meta.detail,
        enabled: channel.kind === 'in_app' ? true : channel.enabled,
      }
    })
  },

  async setNotification(id, enabled) {
    await api(`/notifications/channels/${id}`, { method: 'PUT', json: { enabled } })
  },

  async getAudit() {
    const page = await api<{ items: RawAudit[] }>('/audit?page_size=100')
    return page.items.map(toAudit)
  },

  async getSystem() {
    const status = await api<{
      status: string
      version: string
      checks: Record<string, RawCheck>
      started_at: string
    }>('/system/status')
    return {
      items: Object.entries(status.checks).map(([key, check]) => {
        const meta = SYSTEM_META[key] ?? { name: key, impact: '' }
        const state =
          check.status === 'ok' ? 'ok' : check.status === 'down' || check.status === 'error' ? 'down' : 'degraded'
        return {
          key,
          name: meta.name,
          status: state as 'ok' | 'degraded' | 'down',
          note: check.detail || (state === 'ok' ? '正常' : '需要处理'),
          impact: meta.impact,
        }
      }),
      last_backup_at: null,
      advanced: [
        { label: '版本', value: status.version },
        { label: '整体状态', value: status.status === 'ok' ? '全部正常' : '有项目需要注意' },
        { label: '启动时间', value: status.started_at.slice(0, 19).replace('T', ' ') },
      ],
    }
  },

  async runBackup() {
    const result = await api<{ file_name: string; size: number }>('/system/backup', { method: 'POST' })
    return result.file_name
  },
}
