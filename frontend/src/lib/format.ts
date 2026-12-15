import type { DocumentRole, Jurisdiction } from './types'

/** 材料角色：名称、说明。招标资料与投标文件是主角，单独成区。 */
export const ROLES: Record<DocumentRole, { label: string; hint: string }> = {
  tender: { label: '招标资料', hint: '采购文件、答疑澄清、最高限价依据等' },
  bid: { label: '投标文件', hint: '每家投标人单独存放，互不混在一起' },
  platform: { label: '平台数据', hint: '平台导出的报价、上传记录、专家名单等' },
  evaluation: { label: '评标资料', hint: '评标办法、评分表等' },
}

export const PROCUREMENT_MODES = ['公开招标', '邀请招标', '竞争性磋商', '竞争性谈判', '询价', '单一来源采购', '议标']

export const JURISDICTIONS: Record<Jurisdiction, string> = {
  gov: '政府采购',
  construction: '建设工程',
  common: '通用',
}

/** 项目阶段。用词见《产品用语表》第 4 章。 */
// 与后端 PROJECT_STAGES 对齐：draft 是旧库的默认值，按“准备材料”显示
export const STAGES: Record<string, string> = {
  draft: '准备材料',
  materials: '准备材料',
  inspecting: '审查中',
  reviewing: '复核中',
  archived: '已归档',
}

/** 两个审查阶段：全称与简称相同，界面上不再出现标前、标中。 */
export const STAGE_LABEL = { pre: '招标文件审查', mid: '投标文件审查' } as const

export const STAGE_SHORT = STAGE_LABEL

/** 材料解析状态 */
export const PARSE_LABEL: Record<string, string> = {
  // “待解析”改说“未读取”：材料上传后不一定马上被某一阶段的分析读到，
  // 写成“待解析”会让人以为系统出了问题；它只是还没被某一次分析用过
  pending: '未读取',
  parsing: '读取中',
  parsed: '已读取',
  failed: '读取失败',
}

/** 上传入口允许的扩展名，与后端白名单一致。 */
export const ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.xlsx', '.csv', '.txt', '.md', '.html', '.htm', '.json']

/** 等级从重到轻；不在表里的排在最后。 */
export const GRADE_ORDER = [
  '重点关注',
  '重点核查',
  '疑似风险',
  '疑似异常',
  '一般关注',
  '未发现异常',
  '未发现异常线索',
  '暂无法评级',
]

export function gradeRank(grade: string): number {
  const index = GRADE_ORDER.indexOf(grade)
  return index < 0 ? 99 : index
}

/** 等级语义色：颜色 + 圆点 + 文字三重编码。 */
export const GRADE_STYLE: Record<string, { text: string; bg: string; border: string; dot: string }> = {
  重点关注: { text: 'text-grade-high', bg: 'bg-grade-high-bg', border: 'border-grade-high-border', dot: 'bg-grade-high' },
  重点核查: { text: 'text-grade-high', bg: 'bg-grade-high-bg', border: 'border-grade-high-border', dot: 'bg-grade-high' },
  疑似风险: { text: 'text-grade-suspect', bg: 'bg-grade-suspect-bg', border: 'border-grade-suspect-border', dot: 'bg-grade-suspect' },
  疑似异常: { text: 'text-grade-suspect', bg: 'bg-grade-suspect-bg', border: 'border-grade-suspect-border', dot: 'bg-grade-suspect' },
  一般关注: { text: 'text-grade-watch', bg: 'bg-grade-watch-bg', border: 'border-grade-watch-border', dot: 'bg-grade-watch' },
  未发现异常: { text: 'text-grade-ok', bg: 'bg-grade-ok-bg', border: 'border-grade-ok-border', dot: 'bg-grade-ok' },
  未发现异常线索: { text: 'text-grade-ok', bg: 'bg-grade-ok-bg', border: 'border-grade-ok-border', dot: 'bg-grade-ok' },
  暂无法评级: { text: 'text-grade-pending', bg: 'bg-grade-pending-bg', border: 'border-grade-pending-border', dot: 'bg-grade-pending' },
}

/** 等级的实色（色条、图谱连线用）：统一取 tokens 的语义变量，改色只改 tokens.css。 */
export const GRADE_COLOR: Record<string, string> = {
  重点关注: 'var(--tone-high-solid)',
  重点核查: 'var(--tone-high-solid)',
  疑似风险: 'var(--tone-suspect-solid)',
  疑似异常: 'var(--tone-suspect-solid)',
  一般关注: 'var(--tone-watch-solid)',
  未发现异常: 'var(--tone-ok-solid)',
  未发现异常线索: 'var(--tone-ok-solid)',
  暂无法评级: 'var(--tone-pending-solid)',
}

export function gradeStyle(grade: string) {
  return GRADE_STYLE[grade] ?? GRADE_STYLE['暂无法评级']
}

export function gradeColor(grade: string | null | undefined): string {
  return GRADE_COLOR[grade ?? ''] ?? GRADE_COLOR['暂无法评级']
}

export const RUN_STATUS_LABEL: Record<string, string> = {
  queued: '排队中',
  running: '审查中',
  succeeded: '已完成',
  failed: '未完成',
  cancelled: '已取消',
}

/** 审查方式。模型没有参与时必须把原因写出来，不能只写“仅规则”。 */
export const MODE_LABEL: Record<string, string> = {
  rule: '规则命中（未启用模型研判）',
  'rule+model': '规则初筛 + 智能研判',
}

export function modeText(mode: string | null | undefined): string {
  return MODE_LABEL[mode ?? ''] ?? MODE_LABEL.rule
}

export interface GradeSegment {
  grade: string
  count: number
  pct: number
}

/** 等级分布条的数据：按从重到轻排列，带占比。 */
export function gradeSegments(grades: Record<string, unknown> | null | undefined): GradeSegment[] {
  const entries = Object.entries(grades ?? {})
    .map(([grade, value]) => [grade, Number(value) || 0] as const)
    .filter(([, count]) => count > 0)
    .sort((a, b) => gradeRank(a[0]) - gradeRank(b[0]))
  const total = entries.reduce((sum, [, count]) => sum + count, 0)
  return entries.map(([grade, count]) => ({ grade, count, pct: total ? (count / total) * 100 : 0 }))
}

/** 一句话的等级分布：“重点核查 10 · 疑似异常 1”。 */
export function gradeSummary(grades: Record<string, unknown> | null | undefined): string {
  return gradeSegments(grades)
    .map((item) => `${item.grade} ${item.count}`)
    .join(' · ')
}

export function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1000) return `${(size / 1024).toFixed(1)} KB`
  if (size < 1024 ** 3) return `${(size / 1024 ** 2).toFixed(1)} MB`
  return `${(size / 1024 ** 3).toFixed(2)} GB`
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/** 2026-12-07T10:47:35.699692Z → 2026-12-07 18:47（按本地时间显示）。 */
export function formatTime(iso: string | null | undefined, withTime = true): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const day = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  return withTime ? `${day} ${pad(date.getHours())}:${pad(date.getMinutes())}` : day
}

export function formatDuration(from: string | null, to: string | null): string {
  if (!from) return '—'
  const end = to ? new Date(to).getTime() : Date.now()
  const seconds = Math.max(0, Math.round((end - new Date(from).getTime()) / 1000))
  if (seconds < 60) return `${seconds} 秒`
  return `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`
}

export function extensionOf(fileName: string): string {
  const index = fileName.lastIndexOf('.')
  return index >= 0 ? fileName.slice(index).toLowerCase() : ''
}

/** 文件类型标签与主色，用于列表里的类型徽标。 */
export function fileKind(fileName: string): { label: string; tone: string } {
  const table: Record<string, { label: string; tone: string }> = {
    '.pdf': { label: 'PDF', tone: 'bg-grade-high-bg text-grade-high border-grade-high-border' },
    '.docx': { label: 'Word', tone: 'bg-grade-watch-bg text-grade-watch border-grade-watch-border' },
    '.txt': { label: '文本', tone: 'bg-muted text-muted-foreground border-border' },
    '.md': { label: 'Markdown', tone: 'bg-muted text-muted-foreground border-border' },
    '.html': { label: '网页', tone: 'bg-muted text-muted-foreground border-border' },
    '.htm': { label: '网页', tone: 'bg-muted text-muted-foreground border-border' },
    '.json': { label: 'JSON', tone: 'bg-muted text-muted-foreground border-border' },
    '.doc': { label: 'Word', tone: 'bg-grade-watch-bg text-grade-watch border-grade-watch-border' },
    '.xlsx': { label: 'Excel', tone: 'bg-grade-ok-bg text-grade-ok border-grade-ok-border' },
    '.xls': { label: 'Excel', tone: 'bg-grade-ok-bg text-grade-ok border-grade-ok-border' },
    '.csv': { label: 'CSV', tone: 'bg-grade-ok-bg text-grade-ok border-grade-ok-border' },
  }
  const extension = extensionOf(fileName)
  return (
    table[extension] ?? {
      label: (extension.slice(1) || '文件').toUpperCase(),
      tone: 'bg-grade-pending-bg text-grade-pending border-grade-pending-border',
    }
  )
}

export function isAccepted(fileName: string): boolean {
  return ACCEPTED_EXTENSIONS.includes(extensionOf(fileName))
}

/** 把步骤明细（后端给的键值）转成可读的行。调用明细这类长列表单独展示，不混在概览里。 */
export function detailRows(detail: Record<string, unknown>): Array<[string, string]> {
  return Object.entries(detail)
    .filter(([key, value]) => key !== '调用明细' && value !== null && value !== undefined && value !== '')
    .map(([key, value]) => {
      if (Array.isArray(value)) {
        const items = value.map((item) => (item && typeof item === 'object' ? Object.values(item as object).join('：') : String(item)))
        return [key, items.join('；')]
      }
      if (value && typeof value === 'object') {
        return [key, Object.entries(value as object).map(([k, v]) => `${k} ${v}`).join('，')]
      }
      return [key, String(value)]
    })
}
