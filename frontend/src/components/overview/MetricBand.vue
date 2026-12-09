<script setup lang="ts">
/**
 * 总览顶部的指标带：一块面板用发丝线分成四格，不是四张卡片。
 * 每格：12 像素的名称、滚动的大数字、这个数怎么算的；整格可点，去对应的列表。
 */
import { ArrowUpRight } from '@lucide/vue'

import CountUp from '@/components/viz/CountUp.vue'
import type { OverviewMetric } from '@/lib/types/analysis'

defineProps<{ metrics: OverviewMetric[] }>()
</script>

<template>
  <section class="panel overflow-hidden" aria-label="关键指标">
    <div class="metric-grid">
      <RouterLink
        v-for="metric in metrics"
        :key="metric.key"
        :to="metric.to"
        class="group relative flex min-w-0 flex-col gap-2.5 px-6 py-5 transition-colors duration-150 hover:bg-muted/70"
        :title="`${metric.label}：${metric.how}`"
      >
        <span class="text-xs text-muted-foreground">{{ metric.label }}</span>
        <span class="num text-kpi-lg font-semibold tracking-tight text-foreground">
          <CountUp :value="metric.value" />
        </span>
        <span class="text-xs leading-[1.5] text-foreground-3">{{ metric.how }}</span>
        <ArrowUpRight
          class="absolute top-4 right-4 size-4 text-line-strong transition-colors duration-150 group-hover:text-primary"
          aria-hidden="true"
        />
      </RouterLink>
    </div>
  </section>
</template>

<style scoped>
/* 窄屏两行两列，1024 起一行四格；发丝线只画在格子之间 */
.metric-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.metric-grid > *:nth-child(even) {
  border-left: 1px solid var(--border);
}
.metric-grid > *:nth-child(n + 3) {
  border-top: 1px solid var(--border);
}
@media (min-width: 1024px) {
  .metric-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
  /* 一行四格：第三格改成左边线，去掉第二行的上边线 */
  .metric-grid > *:nth-child(n + 3) {
    border-top: none;
    border-left: 1px solid var(--border);
  }
}
</style>
