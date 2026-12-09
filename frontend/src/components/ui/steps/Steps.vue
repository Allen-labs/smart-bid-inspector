<script setup lang="ts">
import { Check } from '@lucide/vue'

import { cn } from '@/lib/utils'

// 步骤条：向导与审查进度。已完成、进行中、未开始三种状态用图标与文字表达，不只靠颜色。
export interface StepItem {
  title: string
  description?: string
}

const props = defineProps<{ steps: StepItem[]; current: number; class?: string }>()
</script>

<template>
  <ol :class="cn('flex flex-wrap items-center gap-x-2 gap-y-3', props.class)" aria-label="步骤">
    <li v-for="(step, index) in steps" :key="step.title" class="flex items-center gap-2">
      <span
        :class="
          cn(
            'flex size-6 shrink-0 items-center justify-center rounded-full border text-xs font-medium tabular-nums transition-colors duration-150',
            index < current && 'border-primary bg-primary text-primary-foreground',
            index === current && 'border-primary bg-primary-soft text-primary',
            index > current && 'border-border bg-background text-muted-foreground',
          )
        "
        :aria-current="index === current ? 'step' : undefined"
      >
        <Check v-if="index < current" :size="13" :stroke-width="2.5" aria-hidden="true" />
        <template v-else>{{ index + 1 }}</template>
      </span>
      <span class="min-w-0">
        <span :class="cn('block text-sm', index === current ? 'font-medium text-foreground' : 'text-muted-foreground')">{{ step.title }}</span>
        <span v-if="step.description" class="block text-xs text-muted-foreground">{{ step.description }}</span>
      </span>
      <span v-if="index < steps.length - 1" class="mx-1 h-px w-6 bg-border sm:w-10" aria-hidden="true" />
    </li>
  </ol>
</template>
