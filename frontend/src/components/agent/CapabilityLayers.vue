<script setup lang="ts">
/**
 * 分析能力三层：离线规则与知识库、模型、检索平台。
 * 三格并排，状态用颜色、圆点、文字三重编码，并说明这个状态意味着什么。
 */
import type { CapabilityLayer, CapabilityStatus } from '@/lib/types/agent'

defineProps<{ layers: CapabilityLayer[] }>()

const STATUS: Record<CapabilityStatus, { label: string; tone: string }> = {
  available: { label: '可用', tone: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok' },
  partial: { label: '部分可用', tone: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect' },
  unavailable: { label: '不可用', tone: 'border-grade-high-border bg-grade-high-bg text-grade-high' },
}
</script>

<template>
  <div class="grid grid-cols-1 divide-y divide-border md:grid-cols-3 md:divide-x md:divide-y-0">
    <div v-for="layer in layers" :key="layer.key" class="flex flex-col px-5 py-4">
      <div class="flex items-center justify-between gap-3">
        <h3 class="text-sm font-semibold text-foreground">{{ layer.name }}</h3>
        <span :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', STATUS[layer.status].tone]">
          <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
          {{ STATUS[layer.status].label }}
        </span>
      </div>
      <p class="mt-2 text-[13px] leading-[1.7] text-foreground">{{ layer.description }}</p>
      <p class="mt-2 text-xs leading-[1.7] text-muted-foreground">{{ layer.detail }}</p>
    </div>
  </div>
</template>
