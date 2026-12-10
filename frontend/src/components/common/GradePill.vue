<script setup lang="ts">
/**
 * 总览用的风险等级标签。GradeBadge 只认分析结论的五档，
 * 最近完成里还有招标文件体检的等级（重点关注、疑似风险），遇到时按体检家族配色，不落成灰。
 * 颜色、圆点、文字三重编码，与 GradeBadge 同一款式。
 */
import { computed } from 'vue'

import { TENDER_GRADE_TONE, gradeTone } from '@/lib/grades'

const props = withDefaults(defineProps<{ grade: string | null | undefined; size?: 'sm' | 'md' }>(), { size: 'sm' })

const TONE: Record<string, string> = {
  high: 'border-grade-high-border bg-grade-high-bg text-grade-high',
  suspect: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  watch: 'border-grade-watch-border bg-grade-watch-bg text-grade-watch',
  ok: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  pending: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
}

const classes = computed(() => {
  const grade = props.grade
  // 体检等级先查体检对照表；五档分析等级与空值仍走全站的 gradeTone
  const tone = grade && grade in TENDER_GRADE_TONE ? TENDER_GRADE_TONE[grade as keyof typeof TENDER_GRADE_TONE] : gradeTone(grade)
  return TONE[tone]
})

/** 等级为空时显示“未分析”，与 GradeBadge 一致 */
const label = computed(() => props.grade ?? '未分析')
</script>

<template>
  <span
    :class="[
      'inline-flex shrink-0 items-center gap-1.5 rounded-full border font-medium whitespace-nowrap',
      size === 'md' ? 'px-2.5 py-1 text-sm' : 'px-2 py-0.5 text-xs',
      classes,
    ]"
    :data-grade="grade ?? 'none'"
  >
    <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
    {{ label }}
  </span>
</template>
