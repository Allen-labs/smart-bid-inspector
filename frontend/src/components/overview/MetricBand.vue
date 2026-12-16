<script setup lang="ts">
/**
 * 总览态势带：去掉外框与辅助小字，用清晰的大数字与风险等级环图直接呈现核心状态。
 */
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import CountUp from '@/components/viz/CountUp.vue'
import type { OverviewGradeCount, OverviewMetric } from '@/lib/types/overview'

const props = defineProps<{
  metrics: OverviewMetric[]
  grades: OverviewGradeCount[]
  generatedAt: string
  currentProjectId?: string
}>()

const pick = (key: string) => props.metrics.find((metric) => metric.key === key)

const stats = computed(() => [
  { key: 'projects', label: '在管项目', value: pick('projects')?.value ?? 0, to: '/projects' },
  { key: 'analysed', label: '已完成分析', value: pick('analysed')?.value ?? 0, to: '/projects?status=done' },
  { key: 'clues', label: '线索总数', value: pick('clues')?.value ?? 0, to: '/projects' },
  { key: 'pending', label: '待复核线索', value: pick('pending')?.value ?? 0, to: '/projects?status=reviewing' },
])

const ORDER = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
const COLORS: Record<string, string> = {
  重点核查: '#d9534f',
  疑似异常: '#d7932f',
  一般关注: '#5b86c9',
  暂无法评级: '#94a3b8',
  未发现异常: '#2f9e7f',
}
const gradeRows = computed(() =>
  ORDER.map((grade) => ({ grade, count: props.grades.find((row) => row.grade === grade)?.count ?? 0 })).filter((row) => row.count > 0),
)
const gradeTotal = computed(() => gradeRows.value.reduce((sum, row) => sum + row.count, 0))
const radius = 38
const circumference = 2 * Math.PI * radius
const segments = computed(() => {
  let offset = 0
  return gradeRows.value.map((row) => {
    const length = gradeTotal.value ? (row.count / gradeTotal.value) * circumference : 0
    const seg = { ...row, color: COLORS[row.grade] ?? '#5b86c9', dash: `${length} ${circumference - length}`, offset: -offset }
    offset += length
    return seg
  })
})
</script>

<template>
  <section class="flex flex-col gap-5" aria-label="总览">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="font-display text-[26px] leading-tight font-semibold tracking-tight text-foreground">总览</h1>
      <RouterLink
        v-if="currentProjectId"
        :to="`/projects/${currentProjectId}/analysis`"
        class="inline-flex h-9 items-center rounded-lg bg-primary px-4 text-[13px] font-medium text-primary-foreground transition-colors hover:bg-primary-hover"
      >
        继续处理
      </RouterLink>
      <RouterLink v-else to="/projects/new" class="inline-flex h-9 items-center rounded-lg bg-primary px-4 text-[13px] font-medium text-primary-foreground">
        新建项目
      </RouterLink>
    </div>

    <div class="flex flex-col gap-6 border-b border-border pb-6 xl:flex-row xl:items-center xl:justify-between">
      <div class="grid flex-1 grid-cols-2 gap-x-8 gap-y-6 sm:grid-cols-4">
        <RouterLink v-for="item in stats" :key="item.key" :to="item.to" class="group min-w-0">
          <span class="block text-[13px] text-muted-foreground">{{ item.label }}</span>
          <span class="num mt-2 block text-[44px] leading-none font-semibold tracking-tight text-foreground transition-colors group-hover:text-primary sm:text-[50px]">
            <CountUp :value="item.value" />
          </span>
        </RouterLink>
      </div>

      <div class="flex shrink-0 items-center gap-5 xl:border-l xl:border-border xl:pl-8">
        <div class="relative size-[104px] shrink-0">
          <svg viewBox="0 0 100 100" class="size-full -rotate-90" role="img" aria-label="项目风险等级构成">
            <circle cx="50" cy="50" :r="radius" fill="none" stroke="#e7edf5" stroke-width="9" />
            <circle
              v-for="seg in segments"
              :key="seg.grade"
              cx="50"
              cy="50"
              :r="radius"
              fill="none"
              :stroke="seg.color"
              stroke-width="9"
              stroke-linecap="butt"
              :stroke-dasharray="seg.dash"
              :stroke-dashoffset="seg.offset"
            />
          </svg>
          <div class="absolute inset-0 flex flex-col items-center justify-center">
            <span class="num text-[24px] leading-none font-semibold text-foreground">{{ gradeTotal }}</span>
          </div>
        </div>
        <div class="min-w-0">
          <p class="text-[13px] font-medium text-foreground">风险等级分布</p>
          <ul class="mt-2 flex flex-col gap-1.5">
            <li v-for="row in gradeRows" :key="row.grade" class="flex items-center gap-2 text-[13px]">
              <span class="size-2 shrink-0 rounded-full" :style="{ backgroundColor: COLORS[row.grade] ?? '#5b86c9' }" />
              <span class="min-w-0 pr-4 text-muted-foreground">{{ row.grade }}</span>
              <span class="num ml-auto font-medium text-foreground">{{ row.count }}</span>
            </li>
            <li v-if="!gradeRows.length" class="text-[13px] text-muted-foreground">暂无已评级项目</li>
          </ul>
        </div>
      </div>
    </div>
  </section>
</template>