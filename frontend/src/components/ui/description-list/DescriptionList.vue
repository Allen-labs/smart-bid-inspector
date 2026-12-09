<script setup lang="ts">
import { cn } from '@/lib/utils'

// 描述列表：名称与取值成对出现（审查方式、用时、完成于、线索数）。
export interface DescriptionItem {
  label: string
  value: string | number
}

defineProps<{ items: DescriptionItem[]; class?: string }>()
</script>

<template>
  <dl :class="cn('grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm', $props.class)">
    <template v-for="item in items" :key="item.label">
      <dt class="text-muted-foreground">{{ item.label }}</dt>
      <dd class="min-w-0 text-foreground tabular-nums">{{ item.value }}</dd>
    </template>
  </dl>
</template>
