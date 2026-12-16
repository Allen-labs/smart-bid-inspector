<script setup lang="ts">
/**
 * 总览态势带：深色指挥台，把“项目—分析—线索—复核”四个核心数字与风险等级构成放在一个焦点里。
 * 所有数值都来自 /api/overview，不在这里推算接口没有的业务结论。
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
  { key: 'projects', label: '在管项目', value: pick('projects')?.value ?? 0, hint: '当前账号可见全部项目', to: '/projects' },
  { key: 'analysed', label: '已完成分析', value: pick('analysed')?.value ?? 0, hint: '至少完成一次投标分析', to: '/projects?status=done' },
  { key: 'clues', label: '线索总数', value: pick('clues')?.value ?? 0, hint: '最近一次分析合计', to: '/projects' },
  { key: 'pending', label: '待复核线索', value: pick('pending')?.value ?? 0, hint: '等待人工给出复核结论', to: '/projects?status=reviewing' },
])

const ORDER = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
const COLORS: Record<string, string> = {
  重点核查: '#ef6a5e',
  疑似异常: '#f0a94a',
  一般关注: '#7aa7ee',
  暂无法评级: '#8fa3ba',
  未发现异常: '#55c4a3',
}
const gradeRows = computed(() =>
  ORDER.map((grade) => ({ grade, count: props.grades.find((row) => row.grade === grade)?.count ?? 0 })).filter((row) => row.count > 0),
)
const gradeTotal = computed(() => gradeRows.value.reduce((sum, row) => sum + row.count, 0))
const riskyCount = computed(() => (props.grades.find((row) => row.grade === '重点核查')?.count ?? 0) + (props.grades.find((row) => row.grade === '疑似异常')?.count ?? 0))
const severeCount = computed(() => props.grades.find((row) => row.grade === '重点核查')?.count ?? 0)
const radius = 38
const circumference = 2 * Math.PI * radius
const segments = computed(() => {
  let offset = 0
  return gradeRows.value.map((row) => {
    const length = gradeTotal.value ? (row.count / gradeTotal.value) * circumference : 0
    const seg = { ...row, color: COLORS[row.grade] ?? '#7aa7ee', dash: `${length} ${circumference - length}`, offset: -offset }
    offset += length
    return seg
  })
})
const runningCount = computed(() => pick('running')?.value ?? 0)
const timeText = computed(() => {
  const date = new Date(props.generatedAt)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (v: number) => String(v).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
})
</script>

<template>
  <section class="relative overflow-hidden rounded-[18px] bg-[#0c2442] px-6 py-6 text-white shadow-[0_18px_45px_rgba(12,36,66,0.22)] sm:px-8 sm:py-7" aria-label="风险态势总览">
    <div class="pointer-events-none absolute inset-0 opacity-60" aria-hidden="true">
      <div class="absolute -top-24 -right-12 h-72 w-72 rounded-full bg-[#2b67b1]/35 blur-3xl" />
      <div class="absolute -bottom-28 left-1/3 h-64 w-64 rounded-full bg-[#0d7a86]/25 blur-3xl" />
      <div class="overview-grid absolute inset-0" />
    </div>
    <div class="relative flex flex-col gap-7">
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p class="flex items-center gap-2 text-[12px] font-medium tracking-[0.16em] text-[#9cc3f4]">
            <span class="inline-block size-1.5 rounded-full bg-[#53d6bd]" />
            风险分析指挥台
          </p>
          <h1 class="font-display mt-2 text-[26px] leading-tight font-semibold tracking-tight text-white sm:text-[30px]">项目风险与线索态势</h1>
          <p class="mt-2 text-[13px] text-[#b9cde5]">
            数据更新至 <span class="num text-white/90">{{ timeText }}</span>
            <span class="mx-2 text-white/25">|</span>
            重点关注 <span class="num font-semibold text-[#ffd59a]">{{ riskyCount }}</span> 个项目
            <template v-if="severeCount > 0">，其中重点核查 <span class="num font-semibold text-[#ffb4a8]">{{ severeCount }}</span> 个</template>
            <template v-if="runningCount > 0">，<span class="num text-[#8fe3ff]">{{ runningCount }}</span> 个分析进行中</template>
          </p>
        </div>
        <div class="flex items-center gap-2">
          <RouterLink
            v-if="currentProjectId"
            :to="`/projects/${currentProjectId}/analysis`"
            class="inline-flex h-9 items-center rounded-lg bg-white px-4 text-[13px] font-medium text-[#113a66] transition-colors hover:bg-[#eaf2ff]"
          >
            继续处理
          </RouterLink>
          <RouterLink v-else to="/projects/new" class="inline-flex h-9 items-center rounded-lg bg-white px-4 text-[13px] font-medium text-[#113a66]">新建项目</RouterLink>
        </div>
      </div>

      <div class="grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div class="grid grid-cols-2 gap-x-6 gap-y-6 sm:grid-cols-4">
          <RouterLink v-for="item in stats" :key="item.key" :to="item.to" class="group min-w-0 border-l border-white/15 pl-4 transition-colors hover:border-white/45">
            <span class="block text-[12px] text-[#a9c1db]">{{ item.label }}</span>
            <span class="num mt-2 block text-[38px] leading-none font-semibold tracking-tight text-white group-hover:text-[#d7ebff] sm:text-[44px]">
              <CountUp :value="item.value" />
            </span>
            <span class="mt-2 block text-[11px] leading-[1.5] text-[#8fa9c5]">{{ item.hint }}</span>
          </RouterLink>
        </div>

        <div class="flex items-center gap-5 rounded-xl border border-white/10 bg-white/[0.06] px-5 py-4 backdrop-blur-sm">
          <div class="relative size-[118px] shrink-0">
            <svg viewBox="0 0 100 100" class="size-full -rotate-90" role="img" aria-label="项目风险等级构成">
              <circle cx="50" cy="50" :r="radius" fill="none" stroke="rgba(255,255,255,0.10)" stroke-width="9" />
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
              <span class="num text-[26px] leading-none font-semibold text-white">{{ gradeTotal }}</span>
              <span class="mt-1 text-[10px] text-[#9fb7d1]">已评级项目</span>
            </div>
          </div>
          <div class="min-w-0 flex-1">
            <p class="text-[12px] font-medium text-[#d7e6f7]">风险等级分布</p>
            <ul class="mt-2 flex flex-col gap-1.5">
              <li v-for="row in gradeRows" :key="row.grade" class="flex items-center gap-2 text-[12px]">
                <span class="size-2 shrink-0 rounded-full" :style="{ backgroundColor: COLORS[row.grade] ?? '#7aa7ee' }" />
                <span class="min-w-0 flex-1 truncate text-[#c1d3e8]">{{ row.grade }}</span>
                <span class="num font-medium text-white">{{ row.count }}</span>
              </li>
              <li v-if="!gradeRows.length" class="text-[12px] text-[#91aac7]">暂无已评级项目</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.overview-grid {
  background-image: linear-gradient(rgba(255, 255, 255, 0.045) 1px, transparent 1px), linear-gradient(90deg, rgba(255, 255, 255, 0.045) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: linear-gradient(to bottom, rgba(0, 0, 0, 0.65), transparent 85%);
}
</style>