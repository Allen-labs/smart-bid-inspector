<script setup lang="ts">
import type { Component } from 'vue'

import { cn } from '@/lib/utils'

// 提示条：一句话说清状态与影响。info 说明、warning 需要留意、error 需要处理。
const props = withDefaults(
  defineProps<{ tone?: 'info' | 'warning' | 'error'; icon?: Component; class?: string }>(),
  { tone: 'info', icon: undefined, class: '' },
)

const TONES = {
  info: 'border-border bg-muted text-foreground',
  warning: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  error: 'border-grade-high-border bg-grade-high-bg text-grade-high',
} as const
</script>

<template>
  <div :class="cn('flex items-start gap-2 rounded-md border px-3 py-2.5 text-sm', TONES[props.tone], props.class)" role="status">
    <component :is="icon" v-if="icon" class="mt-0.5 size-4 shrink-0" :stroke-width="1.75" aria-hidden="true" />
    <div class="min-w-0 flex-1">
      <slot />
    </div>
    <slot name="action" />
  </div>
</template>
