<script setup lang="ts">
import { cn } from '@/lib/utils'

// 时间线：审查过程里的事件，按时间从上到下。status 决定圆点的语义色。
export interface TimelineItem {
  id: string | number
  title: string
  description?: string
  time?: string
  status?: 'done' | 'running' | 'failed' | 'pending'
}

defineProps<{ items: TimelineItem[]; class?: string }>()

const DOT = {
  done: 'border-grade-ok-border bg-grade-ok',
  running: 'border-primary bg-primary',
  failed: 'border-grade-high-border bg-grade-high',
  pending: 'border-border bg-muted',
} as const
</script>

<template>
  <ol :class="cn('relative space-y-4', $props.class)">
    <li v-for="(item, index) in items" :key="item.id" class="relative flex gap-3">
      <span v-if="index < items.length - 1" class="absolute top-4 bottom-[-16px] left-[5px] w-px bg-border" aria-hidden="true" />
      <span :class="cn('mt-1.5 size-[11px] shrink-0 rounded-full border-2', DOT[item.status ?? 'pending'])" aria-hidden="true" />
      <div class="min-w-0 flex-1">
        <div class="flex flex-wrap items-baseline justify-between gap-x-3">
          <p class="text-sm font-medium text-foreground">{{ item.title }}</p>
          <p v-if="item.time" class="text-xs text-muted-foreground tabular-nums">{{ item.time }}</p>
        </div>
        <p v-if="item.description" class="mt-0.5 text-[13px] leading-[1.6] text-muted-foreground">{{ item.description }}</p>
        <slot name="item" :item="item" />
      </div>
    </li>
  </ol>
</template>
