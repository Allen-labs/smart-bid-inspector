<script setup lang="ts">
/**
 * 总览顶部的指标带：一块面板用发丝线分成五格（项目 / 已分析 / 线索 / 待复核 / 分析中）。
 * 每格：名称、滚动的大数字、这个数怎么算的；接口给了跳转地址的整格可点，没给的原样展示。
 */
import { ArrowUpRight } from '@lucide/vue'

import CountUp from '@/components/viz/CountUp.vue'
import type { OverviewMetric } from '@/lib/types/overview'

defineProps<{ metrics: OverviewMetric[] }>()
</script>

<template>
  <section class="panel overflow-hidden" aria-label="关键指标">
    <div class="metric-grid">
      <component
        :is="metric.to ? 'RouterLink' : 'div'"
        v-for="(metric, index) in metrics"
        :key="metric.key"
        :to="metric.to ?? undefined"
        class="group relative flex min-w-0 flex-col gap-2 px-6 py-5 transition-colors duration-150"
        :class="metric.to ? 'hover:bg-muted/70' : ''"
        :title="`${metric.label}：${metric.how}`"
      >
        <span class="text-xs text-muted-foreground">{{ metric.label }}</span>
        <span class="num text-kpi font-semibold tracking-tight text-foreground">
          <CountUp :value="metric.value" />
        </span>
        <span class="text-xs leading-[1.5] text-foreground-3">{{ metric.how }}</span>
        <ArrowUpRight
          v-if="metric.to"
          class="absolute top-4 right-4 size-4 text-line-strong transition-colors duration-150 group-hover:text-primary"
          aria-hidden="true"
        />
        <!-- 发丝线只画在格子之间；窄屏两列，1024 起一行五格 -->
        <span
          v-if="index % 2 === 1"
          class="absolute inset-y-0 left-0 w-px bg-border lg:hidden"
          aria-hidden="true"
        />
        <span
          v-if="index >= 2"
          class="absolute inset-x-0 top-0 h-px bg-border lg:hidden"
          aria-hidden="true"
        />
        <span
          v-if="index > 0"
          class="absolute inset-y-0 left-0 hidden w-px bg-border lg:block"
          aria-hidden="true"
        />
      </component>
    </div>
  </section>
</template>

<style scoped>
/* 窄屏两行两列，1024 起一行五格 */
.metric-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
@media (min-width: 1024px) {
  .metric-grid {
    grid-template-columns: repeat(5, minmax(0, 1fr));
  }
}
</style>
