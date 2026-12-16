<script setup lang="ts">
/** 标中风险等级分布：横向条形，五档等宽对齐，数字直接放在条尾。 */
import { computed } from 'vue'

import type { OverviewGradeCount } from '@/lib/types/overview'

const props = defineProps<{ grades: OverviewGradeCount[] }>()
const ORDER = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
const rows = computed(() =>
  ORDER.map((grade) => ({
    grade,
    count: props.grades.find((row) => row.grade === grade)?.count ?? 0,
  })),
)
const total = computed(() => rows.value.reduce((sum, row) => sum + row.count, 0))
const max = computed(() => Math.max(1, ...rows.value.map((row) => row.count)))
const widthOf = (count: number) => (count > 0 ? `${Math.max(8, Math.round((count / max.value) * 100))}%` : '0%')
const toneOf = (grade: string) => (grade === '重点核查' ? 'bg-grade-high-solid' : grade === '未发现异常' ? 'bg-grade-ok-solid' : grade === '暂无法评级' ? 'bg-line-strong' : 'bg-primary')
</script>

<template>
  <div v-if="total > 0" class="flex flex-col gap-3">
    <div v-for="row in rows" :key="row.grade" class="grid grid-cols-[68px_minmax(0,1fr)_28px] items-center gap-3">
      <span class="truncate text-[13px]" :class="row.count ? 'text-foreground' : 'text-muted-foreground'">{{ row.grade }}</span>
      <span class="relative block h-3 overflow-hidden rounded-full bg-muted">
        <span class="block h-full rounded-full transition-[width] duration-500" :class="toneOf(row.grade)" :style="{ width: widthOf(row.count) }" />
      </span>
      <span class="num text-right text-[13px] font-medium tabular-nums" :class="row.count ? 'text-foreground' : 'text-foreground-3'">{{ row.count }}</span>
    </div>
  </div>
  <p v-else class="py-10 text-center text-[13px] text-muted-foreground">还没有已分析的项目</p>
</template>
