<script setup lang="ts">
/**
 * 分析能力三层：规则库与知识库、模型、全网检索。
 * 三格并排，状态用颜色、圆点、文字三重编码，并说明这个状态意味着什么。
 * 状态来自 /api/assistant/…/judgements 的真实配置，不写死。
 */
import type { CapabilityLayer, CapabilityStatus } from '@/lib/types/agent'

defineProps<{ layers: CapabilityLayer[] }>()

const STATUS: Record<CapabilityStatus, { label: string; tone: string }> = {
  available: { label: '可用', tone: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok' },
  unavailable: { label: '不可用', tone: 'border-grade-high-border bg-grade-high-bg text-grade-high' },
}

/** 后端将来加新状态时，这里按「不可用」处理，不装作可用 */
const toneOf = (status: string) => STATUS[status as CapabilityStatus] ?? STATUS.unavailable
</script>

<template>
  <!-- 右栏不宽：三层竖着排，每层一行，读得顺 -->
  <div class="flex flex-col divide-y divide-border">
    <div v-for="layer in layers" :key="layer.key" class="flex flex-col px-5 py-4">
      <div class="flex items-center justify-between gap-3">
        <h3 class="text-sm font-semibold text-foreground">{{ layer.name }}</h3>
        <span :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', toneOf(layer.status).tone]">
          <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
          {{ toneOf(layer.status).label }}
        </span>
      </div>
      <p class="mt-2 text-[13px] leading-[1.7] text-foreground">{{ layer.description }}</p>
      <p class="mt-2 text-xs leading-[1.7] text-muted-foreground">{{ layer.detail }}</p>
    </div>
  </div>
</template>
