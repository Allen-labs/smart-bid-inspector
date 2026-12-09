/**
 * 配置页夹具：分组与账号（虚构姓名的项目组账号）、角色权限、站内通知规则、审计记录、系统状态。
 * 账号一律是显示名 + 登录名 + 角色 + 所属分组；管理员在界面上统一显示“系统管理员”。
 * 不出现手机号、证件号等个人信息。
 */
import type {
  Account,
  AccountGroup,
  AuditEntry,
  NotificationRule,
  PermissionsBoard,
  SystemBoard,
} from '@/lib/types/settings'
import { tz } from './catalog'

/* ---------------------------------- 分组与账号 ---------------------------------- */

export const GROUPS: AccountGroup[] = [
  { id: 'g-park', name: '园区设施管理组', project_count: 2 },
  { id: 'g-buy1', name: '采购一组', project_count: 2 },
  { id: 'g-buy2', name: '采购二组', project_count: 1 },
  { id: 'g-logistics', name: '后勤保障组', project_count: 1 },
]

export const ACCOUNTS: Account[] = [
  {
    id: 'acc-admin',
    display_name: '系统管理员',
    username: 'admin',
    role: 'admin',
    group_ids: [],
    status: 'active',
    joined_at: tz('2026-01-12T09:00:00'),
  },
  {
    id: 'acc-zhu',
    display_name: '竺文岚',
    username: 'zhuwenlan',
    role: 'operator',
    group_ids: ['g-park'],
    status: 'active',
    joined_at: tz('2026-02-23T09:30:00'),
  },
  {
    id: 'acc-chi',
    display_name: '池叙白',
    username: 'chixubai',
    role: 'reviewer',
    group_ids: ['g-park', 'g-buy1'],
    status: 'active',
    joined_at: tz('2026-02-23T09:40:00'),
  },
  {
    id: 'acc-qu',
    display_name: '屈望舒',
    username: 'quwangshu',
    role: 'leader',
    group_ids: ['g-park', 'g-logistics'],
    status: 'active',
    joined_at: tz('2026-02-20T08:50:00'),
  },
]

/** 角色能做什么：四种角色 × 权限点。权限按分组，组内协同，没有逐级审批。 */
export const PERMISSIONS_BOARD: PermissionsBoard = {
  roles: ['admin', 'operator', 'reviewer', 'leader'],
  capabilities: [
    { key: 'project.view', label: '看项目', roles: { admin: true, operator: true, reviewer: true, leader: true } },
    { key: 'material.upload', label: '上传材料', roles: { admin: true, operator: true, reviewer: false, leader: false } },
    { key: 'run.start', label: '开始分析', roles: { admin: true, operator: true, reviewer: false, leader: false } },
    { key: 'finding.review', label: '复核线索', roles: { admin: true, operator: false, reviewer: true, leader: false } },
    { key: 'report.export', label: '导出报告', roles: { admin: true, operator: true, reviewer: true, leader: true } },
    { key: 'rule.maintain', label: '维护规则', roles: { admin: true, operator: false, reviewer: false, leader: false } },
    { key: 'external.configure', label: '配置检索源', roles: { admin: true, operator: false, reviewer: false, leader: false } },
    { key: 'user.manage', label: '管理用户', roles: { admin: true, operator: false, reviewer: false, leader: false } },
    { key: 'audit.view', label: '看审计记录', roles: { admin: true, operator: false, reviewer: false, leader: false } },
  ],
}

/* ---------------------------------- 站内通知 ---------------------------------- */

export const NOTIFICATION_RULES: NotificationRule[] = [
  {
    id: 'nt-analysis-done',
    event: '分析完成',
    audience: '项目的经办人、复核人',
    detail: '分析出结果时提醒，点开进入项目的分析页。',
    enabled: true,
  },
  {
    id: 'nt-key-group',
    event: '发现重点核查的关联组',
    audience: '项目的经办人、复核人',
    detail: '出现重点核查级别的关联组时提醒，附关联组的名称。',
    enabled: true,
  },
  {
    id: 'nt-review-mine',
    event: '有人复核了我提的线索',
    audience: '提出线索的经办人',
    detail: '复核结论（确认、排除、改判）落定后提醒提出人。',
    enabled: true,
  },
  {
    id: 'nt-missing-data',
    event: '缺材料不能分析',
    audience: '项目的经办人',
    detail: '要补的材料齐了才能开始分析，缺什么在提醒里写明。',
    enabled: true,
  },
  {
    id: 'nt-report-export',
    event: '风险分析报告已导出',
    audience: '项目的经办人、复核人',
    detail: '报告导出后提醒参与这个项目的人。',
    enabled: false,
  },
  {
    id: 'nt-system-issue',
    event: '系统状态异常',
    audience: '管理员',
    detail: '数据库、文件存储或模型服务不可用时提醒管理员。',
    enabled: true,
  },
]

/* ---------------------------------- 审计记录 ---------------------------------- */

export const AUDIT_ENTRIES: AuditEntry[] = [
  { id: 'ad-01', at: tz('2026-12-09T09:12:00'), actor: '系统管理员', action: '登录', target: '系统管理员', outcome: '成功', group: '登录与账号' },
  { id: 'ad-02', at: tz('2026-12-09T08:47:00'), actor: '池叙白', action: '复核线索：确认', target: '同机上传投标文件（园区路灯养护）', outcome: '成功', group: '线索与复核' },
  { id: 'ad-03', at: tz('2026-12-08T17:30:00'), actor: '系统管理员', action: '手动备份', target: '全系统备份', outcome: '成功', group: '系统配置' },
  { id: 'ad-04', at: tz('2026-12-08T16:05:00'), actor: '竺文岚', action: '开始分析', target: '员工办公笔记本电脑及台式机采购项目', outcome: '成功', group: '项目与分析' },
  { id: 'ad-05', at: tz('2026-12-08T15:40:00'), actor: '竺文岚', action: '上传材料', target: '开标记录导出表（办公电脑采购）', outcome: '成功', group: '项目与分析' },
  { id: 'ad-06', at: tz('2026-12-08T14:22:00'), actor: '池叙白', action: '复核线索：排除', target: '报价呈规律性递减（滨江景观运维）', outcome: '成功', group: '线索与复核' },
  { id: 'ad-07', at: tz('2026-12-08T11:18:00'), actor: '屈望舒', action: '向助手提问', target: '智能体助手', outcome: '成功', group: '线索与复核' },
  { id: 'ad-08', at: tz('2026-12-08T10:03:00'), actor: '系统管理员', action: '调整规则阈值', target: '自主章节文本高度相似', outcome: '成功', group: '规则库' },
  { id: 'ad-09', at: tz('2026-12-07T18:44:00'), actor: '屈望舒', action: '导出风险分析报告', target: '培训中心教学楼修缮工程项目', outcome: '成功', group: '报告' },
  { id: 'ad-10', at: tz('2026-12-07T16:51:00'), actor: '竺文岚', action: '登记人工查询', target: '国家企业信用信息公示系统 · 上海昶垣照明工程有限公司', outcome: '成功', group: '检索平台' },
  { id: 'ad-11', at: tz('2026-12-07T15:36:00'), actor: '系统管理员', action: '打开联网开关', target: '检索平台', outcome: '成功', group: '检索平台' },
  { id: 'ad-12', at: tz('2026-12-07T09:26:00'), actor: '池叙白', action: '登录', target: '池叙白', outcome: '成功', group: '登录与账号' },
  { id: 'ad-13', at: tz('2026-12-06T17:12:00'), actor: '系统管理员', action: '新建用户', target: '池叙白', outcome: '成功', group: '登录与账号' },
  { id: 'ad-14', at: tz('2026-12-06T16:40:00'), actor: '屈望舒', action: '开始分析', target: '数据园区安保服务采购项目', outcome: '未成功', group: '项目与分析' },
  { id: 'ad-15', at: tz('2026-12-06T16:38:00'), actor: '屈望舒', action: '向助手提问', target: '智能体助手', outcome: '成功', group: '线索与复核' },
  { id: 'ad-16', at: tz('2026-12-05T14:09:00'), actor: '屈望舒', action: '导出风险分析报告', target: '2026年度园区路灯及景观照明养护工程', outcome: '成功', group: '报告' },
  { id: 'ad-17', at: tz('2026-12-05T11:32:00'), actor: '系统管理员', action: '停用账号', target: '临时账号', outcome: '成功', group: '登录与账号' },
  { id: 'ad-18', at: tz('2026-12-04T15:55:00'), actor: '竺文岚', action: '上传材料', target: '评分汇总表（办公电脑采购）', outcome: '未成功', group: '项目与分析' },
  { id: 'ad-19', at: tz('2026-12-04T15:57:00'), actor: '竺文岚', action: '上传材料', target: '评分汇总表（办公电脑采购）', outcome: '成功', group: '项目与分析' },
  { id: 'ad-20', at: tz('2026-12-04T10:20:00'), actor: '池叙白', action: '复核线索：确认', target: '投标文件同一段落重复（园区路灯养护）', outcome: '成功', group: '线索与复核' },
  { id: 'ad-21', at: tz('2026-12-03T16:30:00'), actor: '系统管理员', action: '修改通知', target: '站内通知 · 风险分析报告已导出', outcome: '成功', group: '系统配置' },
  { id: 'ad-22', at: tz('2026-12-03T09:05:00'), actor: '屈望舒', action: '登录', target: '屈望舒', outcome: '成功', group: '登录与账号' },
  { id: 'ad-23', at: tz('2026-12-02T14:48:00'), actor: '屈望舒', action: '删除项目', target: '绿化养护零星工程询价项目', outcome: '已拒绝', group: '项目与分析' },
  { id: 'ad-24', at: tz('2026-12-02T10:11:00'), actor: '系统管理员', action: '重置密码', target: '竺文岚', outcome: '成功', group: '登录与账号' },
]

/* ---------------------------------- 系统状态 ---------------------------------- */

export const SYSTEM_BOARD: SystemBoard = {
  items: [
    {
      key: 'database',
      name: '数据库',
      status: 'ok',
      note: '运行正常，今晚 02:00 完成一次自动备份。',
      impact: '项目、材料与分析结果的读写都依赖它；它不可用时整个系统无法工作。',
    },
    {
      key: 'storage',
      name: '文件存储',
      status: 'ok',
      note: '剩余空间充足。',
      impact: '材料上传与报告导出落在这里；空间不足时上传会被拒绝。',
    },
    {
      key: 'model',
      name: '模型服务',
      status: 'ok',
      note: '连通正常，最近一次探测 620 毫秒返回。',
      impact: '模型服务不可用时，模型不参与逐条判断，分析以规则结果为准并在结论中注明。',
    },
    {
      key: 'retrieval',
      name: '检索平台',
      status: 'degraded',
      note: '3 个检索源已接入，另外 3 个等凭据、7 个只能人工查询。',
      impact: '部分检索源未接入时，对应线索要靠人工查询登记补证，不影响其余结论。',
    },
    {
      key: 'backup',
      name: '备份',
      status: 'ok',
      note: '自动备份每晚 02:00 执行，保留最近 30 天。',
      impact: '备份失败时数据仍可正常使用，但意外中断后可能丢最近一天的改动。',
    },
  ],
  last_backup_at: tz('2026-12-08T17:30:00'),
  advanced: [
    { label: '数据存放', value: '数据保存在本机，随服务一起启动与关闭，不需要单独维护。' },
    { label: '备份策略', value: '每晚自动备份一次，保留最近 30 天，超出后自动清理；手动备份立即执行一次。' },
    { label: '模型服务', value: '每 10 分钟自检一次连通性；不配置时分析照常运行，只是没有模型意见。' },
    { label: '访问凭据', value: '检索平台的凭据加密保存，页面上只显示掩码，提交后任何人看不到原值。' },
    { label: '记录保留', value: '审计记录只追加、不修改，账号停用后记录照常保留。' },
  ],
}
