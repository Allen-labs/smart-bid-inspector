<script setup lang="ts">
/**
 * 标中风险等级分布：横向条形图，按等级从重到轻。
 * 条形只区分等级语义，数字直接标在条尾，省掉图例；0 值不画条，避免视觉噪音。
 */
import { computed } from 'vue'

import G2Chart from '@/components/viz/G2Chart.vue'
import type { OverviewGradeCount } from '@/lib/types/overview'

const props = defineProps<{ grades: OverviewGradeCount[] }>()

/** 五档的固定顺序与颜色：与全站等级色一致 */
const ORDER = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
/** 条形统一品牌蓝，只有最重一档用风险红：颜色表达轻重，不铺满五种色 */
const COLOR: Record<string, string> = {
  重点核查: '#b02a23',
  疑似异常: '#2f5bd8',
  一般关注: '#2f5bd8',
  暂无法评级: '#8c99a9',
  未发现异常: '#2f5bd8',
}

const rows = computed(() =>
  ORDER.map((grade) => ({
    grade,
    count: props.grades.find((row) => row.grade === grade)?.count ?? 0,
  })),
)

const total = computed(() => rows.value.reduce((sum, row) => sum + row.count, 0))

const spec = computed(() => ({
  type: 'interval',
  data: rows.value,
  encode: { x: 'grade', y: 'count', color: 'grade' },
  scale: {
    x: { domain: ORDER },
    y: { nice: true, tickCount: 3, domainMin: 0 },
    color: { domain: ORDER, range: ORDER.map((grade) => COLOR[grade]) },
  },
  coordinate: { transform: [{ type: 'transpose' }] },
  axis: {
    x: { title: false, labelFontSize: 12, labelFill: '#667386', tick: false, line: false },
    y: { title: false, labelFontSize: 12, labelFill: '#8b97a8', grid: true, gridStroke: '#eef1f6', tick: false, line: false },
  },
  legend: false,
  style: { radiusTopRight: 4, radiusBottomRight: 4, maxWidth: 18, fill: (d: { count: number }) => (d.count > 0 ? undefined : 'transparent') },
  animate: { enter: { type: 'growInX' } },
  tooltip: { title: (d: { grade: string }) => d.grade, items: [{ field: 'count', name: '项目数' }] },
}))
</script>

<template>
  <div v-if="total > 0" class="flex items-stretch gap-3">
    <div class="min-w-0 flex-1"><G2Chart :spec="spec" :height="216" /></div>
    <ul class="flex w-16 shrink-0 flex-col justify-around py-4 text-right">
      <li v-for="row in rows" :key="row.grade" class="text-[13px] tabular-nums">
        <span :class="row.count ? 'font-semibold text-foreground' : 'text-muted-foreground/50'">{{ row.count }}</span>
      </li>
    </ul>
  </div>
  <p v-else class="py-12 text-center text-[13px] text-muted-foreground">还没有已分析的项目</p>
</template>
