<script setup lang="ts">
import { cn } from '@/lib/utils'

// 分段控件：两三个互斥选项（全部/只看差异、概览/明细）。选中项白底，不加色条。
export interface SegmentOption {
  value: string
  label: string
  count?: number
}

defineProps<{ options: SegmentOption[]; class?: string }>()
const model = defineModel<string>({ required: true })
</script>

<template>
  <div
    role="tablist"
    :class="cn('inline-flex h-8 items-center gap-0.5 rounded-md bg-muted p-0.5', $props.class)"
  >
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      role="tab"
      :aria-selected="model === option.value"
      :class="
        cn(
          'inline-flex h-7 items-center gap-1.5 rounded-[6px] px-2.5 text-[13px] whitespace-nowrap transition-colors duration-150',
          model === option.value
            ? 'bg-card font-medium text-foreground shadow-card'
            : 'text-muted-foreground hover:text-foreground',
        )
      "
      @click="model = option.value"
    >
      {{ option.label }}
      <span v-if="option.count !== undefined" class="text-xs tabular-nums opacity-70">{{ option.count }}</span>
    </button>
  </div>
</template>
