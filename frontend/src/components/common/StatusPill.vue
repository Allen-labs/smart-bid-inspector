<script setup lang="ts">
import { computed } from 'vue'

import { cn } from '@/lib/utils'

const props = defineProps<{ status: 'ok' | 'degraded' | 'down' | 'unknown' | 'checking'; label?: string }>()

// 状态用颜色、圆点和文字一起表达，不只靠颜色
const TONES: Record<typeof props.status, string> = {
  ok: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  degraded: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  down: 'border-grade-high-border bg-grade-high-bg text-grade-high',
  unknown: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
  checking: 'border-border bg-secondary text-muted-foreground',
}
const LABELS: Record<typeof props.status, string> = {
  ok: '运行正常',
  degraded: '部分功能受限',
  down: '服务异常',
  unknown: '连接不上',
  checking: '检测中',
}

const tone = computed(() => TONES[props.status])
const text = computed(() => props.label ?? LABELS[props.status])
</script>

<template>
  <span :class="cn('inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', tone)">
    <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
    {{ text }}
  </span>
</template>
