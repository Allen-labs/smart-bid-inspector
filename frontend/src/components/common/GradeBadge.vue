<script setup lang="ts">
/** 风险等级或线索等级的标签：颜色、圆点、文字三重编码。grade 为空时显示“未分析”。 */
import { computed } from 'vue'

import { gradeTone } from '@/lib/grades'

const props = withDefaults(defineProps<{ grade: string | null | undefined; size?: 'sm' | 'md' }>(), { size: 'sm' })

const TONE: Record<string, string> = {
  high: 'border-grade-high-border bg-grade-high-bg text-grade-high',
  suspect: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  watch: 'border-grade-watch-border bg-grade-watch-bg text-grade-watch',
  ok: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  pending: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
}
const classes = computed(() => TONE[gradeTone(props.grade)])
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
    {{ grade ?? '未分析' }}
  </span>
</template>
