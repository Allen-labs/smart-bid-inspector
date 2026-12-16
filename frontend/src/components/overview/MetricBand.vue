<script setup lang="ts">
/**
 * 总览指标区：四张简洁指标卡 + 风险等级分布面板；只用数字、图表和短标签。
 */
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { FileCheck2, FolderKanban, ListChecks, ScanSearch } from '@lucide/vue'

import CountUp from '@/components/viz/CountUp.vue'
import type { OverviewGradeCount, OverviewMetric } from '@/lib/types/overview'

const props = defineProps<{
  metrics: OverviewMetric[]
  grades: OverviewGradeCount[]
  generatedAt: string
  currentProjectId?: string
}>()

const pick = (key: string) => props.metrics.find((metric) => metric.key === key)
const risky = computed(() => (props.grades.find((r) => r.grade === '重点核查')?.count ?? 0) + (props.grades.find((r) => r.grade === '疑似异常')?.count ?? 0))

const cards = computed(() => [
  { key: 'priority', label: '重点关注项目', value: risky.value, to: '/projects', icon: ScanSearch, tone: 'bg-[#fbeeed] text-[#c4473d]', accent: true },
  { key: 'projects', label: '在管项目', value: pick('projects')?.value ?? 0, to: '/projects', icon: FolderKanban, tone: 'bg-[#edf3fc] text-[#2f5bd8]' },
  { key: 'analysed', label: '已完成分析', value: pick('analysed')?.value ?? 0, to: '/projects?status=done', icon: FileCheck2, tone: 'bg-[#e9f6f1] text-[#1d8a6f]' },
  { key: 'pending', label: '待复核线索', value: pick('pending')?.value ?? 0, to: '/projects?status=reviewing', icon: ListChecks, tone: 'bg-[#fbf3e5] text-[#a66a16]' },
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
</script>

<template>
  <section class="grid gap-4 xl:grid-cols-12" aria-label="关键指标">
    <div class="grid gap-3 sm:grid-cols-2 xl:col-span-8 xl:grid-cols-4">
      <RouterLink
        v-for="card in cards"
        :key="card.key"
        :to="card.to"
        class="panel group flex min-w-0 flex-col justify-between gap-5 px-5 py-4 transition-colors duration-150 hover:border-line-strong"
        :class="card.accent ? 'bg-[#fffafa]' : ''"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="text-[13px] font-medium text-muted-foreground">{{ card.label }}</span>
          <span class="flex size-8 shrink-0 items-center justify-center rounded-md" :class="card.tone">
            <component :is="card.icon" :size="16" :stroke-width="1.75" aria-hidden="true" />
          </span>
        </div>
        <span class="num text-[38px] leading-none font-semibold tracking-tight text-foreground group-hover:text-primary">
          <CountUp :value="card.value" />
        </span>
      </RouterLink>
    </div>

    <section class="panel flex min-w-0 flex-col justify-between px-5 py-4 xl:col-span-4" aria-label="风险等级分布">
      <div class="flex items-baseline justify-between gap-2">
        <h2 class="text-[13px] font-medium text-muted-foreground">风险等级分布</h2>
        <span class="num text-[20px] leading-none font-semibold text-foreground">{{ gradeTotal }}</span>
      </div>
      <div v-if="gradeTotal" class="mt-4 flex h-2.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
        <span
          v-for="row in gradeRows"
          :key="row.grade"
          class="block h-full"
          :style="{ width: `${(row.count / gradeTotal) * 100}%`, backgroundColor: COLORS[row.grade] }"
        />
      </div>
      <ul v-if="gradeRows.length" class="mt-4 grid grid-cols-2 gap-x-4 gap-y-2">
        <li v-for="row in gradeRows" :key="row.grade" class="flex items-center gap-2 text-[13px]">
          <span class="size-2 shrink-0 rounded-full" :style="{ backgroundColor: COLORS[row.grade] }" />
          <span class="min-w-0 truncate text-muted-foreground">{{ row.grade }}</span>
          <span class="num ml-auto font-medium text-foreground">{{ row.count }}</span>
        </li>
      </ul>
      <p v-else class="mt-4 text-[13px] text-muted-foreground">暂无已评级项目</p>
    </section>
  </section>
</template>