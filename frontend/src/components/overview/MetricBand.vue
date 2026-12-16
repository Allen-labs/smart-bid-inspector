<script setup lang="ts">
/**
 * 总览指标带：一排等宽等高的核心数字，先把“先看什么”说清楚。
 * 优先处理单独加重，其余四项保持同样的卡片规格，避免页面横七竖八。
 */
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import CountUp from '@/components/viz/CountUp.vue'
import type { OverviewGradeCount, OverviewMetric } from '@/lib/types/overview'

const props = defineProps<{ metrics: OverviewMetric[]; grades: OverviewGradeCount[] }>()
const pick = (key: string) => props.metrics.find((metric) => metric.key === key)

const risky = computed(() => {
  const wanted = new Set(['重点核查', '疑似异常'])
  return props.grades.filter((row) => wanted.has(row.grade)).reduce((sum, row) => sum + row.count, 0)
})
const severe = computed(() => props.grades.find((row) => row.grade === '重点核查')?.count ?? 0)

const cards = computed(() => [
  {
    key: 'priority', label: '优先处理', value: risky.value, to: '/projects',
    hint: severe.value > 0 ? `其中重点核查 ${severe.value} 个` : '暂无重点核查项目',
    tone: risky.value > 0 ? 'text-grade-high' : 'text-foreground',
  },
  { key: 'projects', label: '项目总数', value: pick('projects')?.value ?? 0, to: '/projects', hint: '当前账号可见', tone: 'text-foreground' },
  { key: 'analysed', label: '已完成分析', value: pick('analysed')?.value ?? 0, to: '/projects', hint: '至少完成一次投标分析', tone: 'text-foreground' },
  { key: 'clues', label: '线索总数', value: pick('clues')?.value ?? 0, to: '/projects', hint: '最近一次分析合计', tone: 'text-foreground' },
  { key: 'pending', label: '待复核', value: pick('pending')?.value ?? 0, to: '/projects?status=reviewing', hint: '尚无复核结论', tone: 'text-grade-suspect' },
])
</script>

<template>
  <section class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5" aria-label="关键指标">
    <RouterLink
      v-for="card in cards"
      :key="card.key"
      :to="card.to"
      class="panel group flex min-h-[126px] min-w-0 flex-col justify-between gap-3 px-5 py-4 transition-colors duration-150 hover:border-line-strong hover:bg-muted/30"
    >
      <span class="flex items-center justify-between gap-2 text-xs font-medium text-muted-foreground">
        {{ card.label }}
        <span class="size-1.5 rounded-full" :class="card.key === 'priority' && risky > 0 ? 'bg-grade-high-solid' : 'bg-line-strong/60'" aria-hidden="true" />
      </span>
      <span class="flex items-end justify-between gap-3">
        <span class="num text-[34px] leading-none font-semibold tracking-tight" :class="card.tone">
          <CountUp :value="card.value" />
        </span>
        <span class="pb-0.5 text-right text-xs leading-[1.45] text-foreground-3">{{ card.hint }}</span>
      </span>
    </RouterLink>
  </section>
</template>
