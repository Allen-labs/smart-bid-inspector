/**
 * 规则库展示标签与用语规范化。
 */
import { CATEGORIES, TENDER_CATEGORIES, TENDER_GRADE_TONE, gradeTone } from '@/lib/grades'
import type { MaterialNeed, RuleChangeAction } from '@/lib/types/library'

export const MATERIAL_NEED_LABEL: Record<MaterialNeed, string> = {
  tender: '招标文件',
  bid: '投标文件',
  platform: '平台导出表',
  evaluation: '评标资料',
  registry: '工商与信用',
  history: '历史项目',
}

export const STRENGTH_LABEL: Record<'strong' | 'weak', string> = {
  strong: '强证据',
  weak: '弱信号',
}

export const CHANGE_ACTION_LABEL: Record<RuleChangeAction, string> = {
  enable: '启停变更',
  disable: '停用规则',
  threshold: '调整阈值',
}

export function categoryNameOf(key: string): string {
  const mid = CATEGORIES.find((item) => item.key === key)
  if (mid) return mid.name
  const pre = TENDER_CATEGORIES.find((item) => item.key === key)
  if (pre) return pre.name
  return key
}

const GRADE_TONE_CLASSES: Record<string, string> = {
  high: 'border-grade-high-border bg-grade-high-bg text-grade-high',
  suspect: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  watch: 'border-grade-watch-border bg-grade-watch-bg text-grade-watch',
  ok: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  pending: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
}

export function ruleGradeClasses(grade: string): string {
  if (grade in TENDER_GRADE_TONE) {
    const tone = TENDER_GRADE_TONE[grade as keyof typeof TENDER_GRADE_TONE]
    return GRADE_TONE_CLASSES[tone] ?? GRADE_TONE_CLASSES.pending!
  }
  return GRADE_TONE_CLASSES[gradeTone(grade)] ?? GRADE_TONE_CLASSES.pending!
}

/** 展示规则名称或说明时，将旧词统一替换为规范用语（不改法规正式名称）。 */
export function sanitizeRuleText(text: string): string {
  return text.replace(/供应商/g, '投标人') // copy-ok：这一行就是在替换旧词本身
}

export function formatRuleTime(iso: string): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  const hours = String(date.getHours()).padStart(2, '0')
  const minutes = String(date.getMinutes()).padStart(2, '0')
  return `${month}-${day} ${hours}:${minutes}`
}
