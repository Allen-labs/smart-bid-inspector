/**
 * 证据高亮用的等级色。
 *
 * 只取设计令牌里的语义色家族，不写字面色值：浅色与深色主题各取各的。
 */
const GRADE_TONE: Record<string, string> = {
  重点关注: 'var(--tone-high)',
  重点核查: 'var(--tone-high)',
  疑似风险: 'var(--tone-suspect)',
  疑似异常: 'var(--tone-suspect)',
  一般关注: 'var(--tone-watch)',
  未发现异常: 'var(--tone-ok)',
  暂无法评级: 'var(--tone-pending)',
}

/** 等级 → 高亮色；不认识的等级用主色。 */
export function gradeHighlightColor(grade: string): string {
  return GRADE_TONE[grade] ?? 'var(--primary)'
}
