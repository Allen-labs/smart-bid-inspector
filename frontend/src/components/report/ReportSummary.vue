<script setup lang="ts">
/**
 * 一、分析摘要：几段结论，加一行关键数字。
 * 每个数字都写清是什么，并且能点：材料与投标人去材料页，关联组与线索跳到线索清单，
 * 未分析的特征跳到未分析事项，已排除的相似到分析页看排除的理由。
 */
import { RouterLink } from 'vue-router'
import { computed } from 'vue'

import CountUp from '@/components/viz/CountUp.vue'
import { traitsOf } from '@/lib/traits'
import type { AnalysisReport } from '@/lib/types/analysis'

const props = defineProps<{ summary: AnalysisReport['summary']; unanalysed?: AnalysisReport['unanalysed']; projectId: string }>()

interface Figure {
  value: number
  /** 数值后的量词，如“家”“份” */
  unit: string
  /** 分子分母式数字（7/9）时给出分母 */
  of?: number
  label: string
  title: string
  /** 去别的页 */
  to?: string
  /** 跳到纸上的另一节 */
  anchor?: string
}

/** 这次没有分析到的类别落在哪几项特征上：一项特征下所有类别都分析了才算分析过 */
/** 这次没有分析到的类别落在哪几项特征上：一项特征下所有类别都分析了才算分析过 */
const analysedTraits = computed(() => {
  const gaps = new Set((props.unanalysed ?? []).map((item) => item.category as string))
  // 报告里没带未分析事项（老运行）时，按摘要里的已分析类别数折算，不编一个数
  if (!props.unanalysed) return Math.min(8, Math.round((props.summary.analysed / 9) * 8))
  return traitsOf('mid').filter((trait) => !trait.categories.some((key) => gaps.has(key))).length
})

const figures = computed<Figure[]>(() => [
  {
    value: props.summary.bidder_count,
    unit: '家',
    label: '投标人',
    title: `这次分析覆盖 ${props.summary.bidder_count} 家投标人，名单在材料页`,
    to: `/projects/${props.projectId}/materials`,
  },
  {
    value: props.summary.document_count,
    unit: '份',
    label: '材料',
    title: `招标文件、各家投标文件与平台导出表共 ${props.summary.document_count} 份，见材料页`,
    to: `/projects/${props.projectId}/materials`,
  },
  {
    value: props.summary.group_count,
    unit: '个',
    label: '关联组',
    title: `聚出了 ${props.summary.group_count} 个关联组，明细在下面的线索清单里`,
    anchor: 'report-issues',
  },
  {
    value: props.summary.clue_count,
    unit: '条',
    label: '线索',
    title: `写进报告的线索共 ${props.summary.clue_count} 条，逐条列在线索清单里`,
    anchor: 'report-issues',
  },
  {
    value: props.summary.excluded_count,
    unit: '处',
    label: '已排除相似',
    title: `比对出 ${props.summary.excluded_count} 处相似，经判断属于公共素材等合理情形，不计入线索；排除的理由在分析页`,
    to: `/projects/${props.projectId}/analysis`,
  },
  {
    value: analysedTraits.value,
    of: 8,
    unit: '项',
    label: '已分析特征',
    title: `八项特征里这次分析了 ${analysedTraits.value} 项，没有分析到的见第四节`,
    anchor: 'report-unanalysed',
  },
])

function scrollTo(anchor?: string) {
  if (!anchor) return
  document.getElementById(anchor)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <div>
    <div class="measure space-y-3">
      <p v-for="(text, index) in summary.paragraphs" :key="index" class="text-justify leading-[1.75]">{{ text }}</p>
    </div>

    <ul class="mt-5 grid grid-cols-3 gap-x-2 gap-y-3 sm:grid-cols-6">
      <li v-for="figure in figures" :key="figure.label" class="min-w-0">
        <RouterLink
          v-if="figure.to"
          :to="figure.to"
          :title="figure.title"
          class="block rounded-sm px-2 py-1.5 transition-colors duration-150 hover:bg-muted"
        >
          <span class="num block text-2xl leading-none font-semibold">
            <CountUp :value="figure.value" /><span v-if="figure.of" class="text-sm font-normal text-muted-foreground">/{{ figure.of }}</span>
            <span class="ml-0.5 text-sm font-normal text-muted-foreground">{{ figure.unit }}</span>
          </span>
          <span class="mt-1.5 block truncate text-xs text-muted-foreground">{{ figure.label }}</span>
        </RouterLink>
        <button
          v-else-if="figure.anchor"
          type="button"
          :title="figure.title"
          class="block w-full rounded-sm px-2 py-1.5 text-left transition-colors duration-150 hover:bg-muted"
          @click="scrollTo(figure.anchor)"
        >
          <span class="num block text-2xl leading-none font-semibold">
            <CountUp :value="figure.value" /><span v-if="figure.of" class="text-sm font-normal text-muted-foreground">/{{ figure.of }}</span>
            <span class="ml-0.5 text-sm font-normal text-muted-foreground">{{ figure.unit }}</span>
          </span>
          <span class="mt-1.5 block truncate text-xs text-muted-foreground">{{ figure.label }}</span>
        </button>
      </li>
    </ul>
  </div>
</template>
