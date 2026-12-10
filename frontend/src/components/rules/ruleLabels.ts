/**
 * 规则库展示标签与用语规范化。规则内容（类别名、等级名）来自领域包，这里只负责配色与旧词替换。
 */
import { TENDER_GRADE_TONE, gradeTone } from '@/lib/grades'
import type { RuleStage, RuleStrength } from '@/lib/types/library'

/** 强度的两个档位：强证据参与风险等级与模型意见，弱信号只提示 */
export const STRENGTH_LABEL: Record<RuleStrength, string> = {
  strong: '强证据',
  weak: '弱信号',
}

export const STAGE_LABEL: Record<RuleStage, string> = {
  pre: '招标文件规则',
  mid: '投标文件规则',
}

const GRADE_TONE_CLASSES: Record<string, string> = {
  high: 'border-grade-high-border bg-grade-high-bg text-grade-high',
  suspect: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  watch: 'border-grade-watch-border bg-grade-watch-bg text-grade-watch',
  ok: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  pending: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
}

/** 等级名配色：招标侧与投标侧的等级名都走同一套语义色 */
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
