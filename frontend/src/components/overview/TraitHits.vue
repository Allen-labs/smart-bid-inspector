<script setup lang="ts">
/**
 * 特征命中：标前七项、标中八项特征，各项目最近一次分析命中的线索数。
 * 一项特征对应一到两个规则类别，条长是这几类线索数的和；顺序按特征点固定，不按命中数重排，
 * 左右两栏上下对着看，同一项永远在同一行。
 * 还有项目没分析这个阶段时，在右侧单独标出项目数，不与线索数混用一把尺子。
 */
import { computed, onMounted, ref } from 'vue'

import { STAGES, traitsOf, type AnalysisStage } from '@/lib/traits'
import type { OverviewCategory, OverviewTopRule } from '@/lib/types/overview'

const props = defineProps<{ mid: OverviewCategory[]; pre: OverviewCategory[]; topRules?: OverviewTopRule[] }>()

interface Row {
  key: string
  name: string
  about: string
  hits: number
  unanalysed: number
}

function rowsOf(stage: AnalysisStage, categories: OverviewCategory[]): Row[] {
  const byKey = new Map(categories.map((item) => [item.key, item]))
  return traitsOf(stage).map((trait) => {
    const members = trait.categories.map((key) => byKey.get(key) ?? { hits: 0, unanalysed_projects: 0 })
    return {
      key: trait.key,
      name: trait.name,
      about: trait.about,
      hits: members.reduce((sum, item) => sum + item.hits, 0),
      unanalysed: Math.max(0, ...members.map((item) => item.unanalysed_projects)),
    }
  })
}

const columns = computed(() =>
  STAGES.map((stage) => {
    const rows = rowsOf(stage.key, stage.key === 'pre' ? props.pre : props.mid)
    return {
      ...stage,
      rows,
      active: rows.filter((row) => row.hits > 0).length,
      total: rows.reduce((sum, row) => sum + row.hits, 0),
      unanalysed: Math.max(0, ...rows.map((row) => row.unanalysed)),
    }
  }),
)

/** 两栏共用一个最大值，条长在标前与标中之间也可比 */
const top = computed(() => Math.max(1, ...columns.value.flatMap((column) => column.rows.map((row) => row.hits))))
const widthOf = (hits: number) => `${hits ? Math.max(5, Math.round((hits / top.value) * 100)) : 0}%`

const hintOf = (row: Row) => `${row.name}：命中 ${row.hits} 条线索${row.unanalysed ? `；${row.unanalysed} 个项目未分析` : ''}`

// 进入时条形依次长出来
const grown = ref(false)
onMounted(() => {
  requestAnimationFrame(() => {
    grown.value = true
  })
})
</script>

<template>
  <div class="flex flex-col">
    <div class="grid grid-cols-1 gap-x-8 gap-y-5 xl:grid-cols-12" data-overview-categories>
      <section v-for="column in columns" :key="column.key" class="min-w-0" :class="column.key === 'mid' ? 'xl:col-span-7' : 'xl:col-span-5'" :aria-label="`${column.short}特征命中`">
        <div class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
          <h3 class="text-[13.5px] font-semibold text-foreground">
            {{ column.short }}<span class="ml-1.5 font-normal text-muted-foreground">{{ column.name }}</span>
          </h3>
          <p class="text-xs leading-5 text-muted-foreground">
            <span class="num font-medium text-foreground">{{ column.active }}</span> 项命中 · 共
            <span class="num font-medium text-foreground">{{ column.total }}</span> 条
            <template v-if="column.unanalysed"> · <span class="num">{{ column.unanalysed }}</span> 个项目未分析</template>
          </p>
        </div>
        <ul class="mt-2.5 flex flex-col gap-1">
          <li v-for="(row, index) in column.rows" :key="row.key">
            <div
              class="grid grid-cols-[104px_minmax(0,1fr)_28px] items-center gap-3 rounded-sm px-2 py-[5px] transition-colors duration-150 hover:bg-muted/70"
              :title="hintOf(row)"
            >
              <span class="truncate text-[13px]" :class="row.hits ? 'text-foreground' : 'text-muted-foreground'">{{ row.name }}</span>
              <span class="relative block h-3.5">
                <span class="absolute inset-y-0 left-0 rounded-xs bg-primary transition-[width] duration-700" :style="{ width: grown ? widthOf(row.hits) : '0%', transitionDelay: `${index * 40}ms` }" />
              </span>
              <span class="num text-right text-[13px] font-medium tabular-nums" :class="row.hits ? 'text-foreground' : 'text-foreground-3'">{{ row.hits }}</span>
            </div>
          </li>
        </ul>
      </section>
    </div>

    <!-- 命中最多的线索：标中按规则编号汇总，名称过长截断但悬停可见全称 -->
    <div v-if="topRules?.length" class="mt-4 border-t border-border pt-3">
      <p class="text-xs font-medium text-muted-foreground">标中命中最多的线索</p>
      <ul class="mt-1.5 grid grid-cols-1 gap-x-6 sm:grid-cols-3">
        <li v-for="rule in topRules" :key="rule.rule_id" class="flex items-baseline gap-2 border-b border-border/60 px-1 py-1.5 last:border-0" :title="rule.title">
          <span class="min-w-0 flex-1 truncate text-[13px] text-foreground">{{ rule.title }}</span>
          <span class="num shrink-0 text-[13px] tabular-nums text-muted-foreground"><span class="font-medium text-foreground">{{ rule.count }}</span> 次</span>
        </li>
      </ul>
    </div>
  </div>
</template>
