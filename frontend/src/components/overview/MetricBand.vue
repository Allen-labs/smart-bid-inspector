<script setup lang="ts">
/**
 * 总览顶部的指标带：左边一块主指标（项目全景的核心数字），右边四格辅指标。
 *
 * 领导打开第一眼要先看到“最要紧的是什么”，所以不把五格做成等大等重：
 * 主块放风险结论（需要重点核查 / 疑似异常的项目数），用等级色与更大的数字；
 * 辅块放规模与工作量（项目、已分析、线索、待复核）。数字都来自接口，没有就不显示。
 */
import { ArrowUpRight } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import CountUp from '@/components/viz/CountUp.vue'
import type { OverviewGradeCount, OverviewMetric } from '@/lib/types/overview'
import { gradeTone } from '@/lib/grades'

const props = defineProps<{ metrics: OverviewMetric[]; grades: OverviewGradeCount[] }>()

const pick = (key: string) => props.metrics.find((metric) => metric.key === key)

/** 需要优先处理的项目：重点核查 + 疑似异常。这是整页最要紧的一个数。 */
const risky = computed(() => {
  const wanted = new Set(['重点核查', '疑似异常'])
  return props.grades.filter((row) => wanted.has(row.grade)).reduce((sum, row) => sum + row.count, 0)
})
/** 最高一档单独计数：领导会先问“有几件最重的” */
const severe = computed(() => props.grades.find((row) => row.grade === '重点核查')?.count ?? 0)

const secondary = computed(() =>
  ['projects', 'analysed', 'clues', 'pending']
    .map((key) => pick(key))
    .filter((metric): metric is OverviewMetric => Boolean(metric)),
)

/** 主块的语气：有最高档就用最高档的红，否则用待复核的琥珀，都没有则中性 */
const heroTone = computed(() => {
  if (severe.value > 0) return gradeTone('重点核查')
  if (risky.value > 0) return gradeTone('疑似异常')
  return gradeTone('未发现异常')
})
const HERO_TEXT: Record<string, string> = {
  high: 'text-grade-high',
  suspect: 'text-grade-suspect',
  ok: 'text-grade-ok',
}
const HERO_DOT: Record<string, string> = {
  high: 'bg-grade-high-solid',
  suspect: 'bg-grade-suspect-solid',
  ok: 'bg-grade-ok-solid',
}
</script>

<template>
  <section class="grid gap-3 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,2fr)]" aria-label="关键指标">
    <!-- 主指标：需要优先处理的项目。点进去是项目列表：列表按风险等级排序，最重的排在最前 -->
    <RouterLink
      to="/projects"
      class="panel group relative flex flex-col justify-between gap-4 overflow-hidden px-6 py-5 transition-colors duration-150 hover:bg-muted/40"
    >
      <span class="absolute inset-y-0 left-0 w-[3px]" :class="HERO_DOT[heroTone]" aria-hidden="true" />
      <div class="flex items-start justify-between gap-3">
        <div>
          <p class="text-xs font-medium text-muted-foreground">需要优先处理</p>
          <p class="mt-1 text-xs leading-[1.5] text-foreground-3">最近一次分析结论为重点核查或疑似异常的项目</p>
        </div>
        <ArrowUpRight class="mt-0.5 size-4 shrink-0 text-line-strong transition-colors duration-150 group-hover:text-primary" aria-hidden="true" />
      </div>
      <div class="flex items-end gap-3">
        <span class="num text-[52px] leading-none font-semibold tracking-tight" :class="HERO_TEXT[heroTone]">
          <CountUp :value="risky" />
        </span>
        <span class="mb-1.5 flex flex-col gap-0.5 text-xs leading-[1.4]">
          <span v-if="severe" class="flex items-center gap-1.5 font-medium text-grade-high">
            <span class="size-1.5 rounded-full bg-grade-high-solid" aria-hidden="true" />
            其中重点核查 <span class="num">{{ severe }}</span> 个
          </span>
          <span v-else class="text-foreground-3">没有重点核查的项目</span>
          <span class="text-foreground-3">查看这些项目</span>
        </span>
      </div>
    </RouterLink>

    <!-- 辅指标：规模与工作量 -->
    <div class="panel grid grid-cols-2 overflow-hidden lg:grid-cols-4">
      <component
        :is="metric.to ? 'RouterLink' : 'div'"
        v-for="(metric, index) in secondary"
        :key="metric.key"
        :to="metric.to ?? undefined"
        class="group relative flex min-w-0 flex-col justify-between gap-2 px-5 py-5 transition-colors duration-150"
        :class="[metric.to ? 'hover:bg-muted/50' : '', index % 2 === 1 ? 'border-l border-border' : '', index >= 2 ? 'border-t border-border lg:border-t-0' : '', index > 0 ? 'lg:border-l lg:border-border' : '']"
        :title="`${metric.label}：${metric.how}`"
      >
        <span class="text-xs text-muted-foreground">{{ metric.label }}</span>
        <span class="num text-[30px] leading-none font-semibold tracking-tight text-foreground">
          <CountUp :value="metric.value" />
        </span>
        <span class="line-clamp-2 text-xs leading-[1.45] text-foreground-3">{{ metric.how }}</span>
      </component>
    </div>
  </section>
</template>
