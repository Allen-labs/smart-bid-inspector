<script setup lang="ts">
/**
 * 风险刻度：五格横条，亮几格就是几级，颜色跟着等级走。
 * 总览的项目卡用它代替圆环——小尺寸的圆环放不下等级名，字会压到弧线上；
 * 五格条没有中心区，怎么缩都不会重叠，一眼还能看出轻重差几档。
 * 文字由旁边的等级标签负责，这里只画刻度，不重复写字。
 */
import { computed } from 'vue'

import { gradeTone } from '@/lib/grades'
import type { RiskGrade } from '@/lib/types/analysis'

const props = withDefaults(defineProps<{ grade: RiskGrade | null; size?: 'sm' | 'md' }>(), { size: 'md' })

/** 亮几格：五级制。未发现异常只亮一格（绿色，风险最低），暂无法评级一格不亮 */
const FILL: Record<RiskGrade, number> = { 重点核查: 5, 疑似异常: 4, 一般关注: 2, 暂无法评级: 0, 未发现异常: 1 }
const tone = computed(() => (props.grade ? `var(--tone-${gradeTone(props.grade)})` : 'var(--tone-pending)'))
const filled = computed(() => (props.grade ? FILL[props.grade] : 0))
const unknown = computed(() => !props.grade || props.grade === '暂无法评级')
</script>

<template>
  <span
    class="inline-flex shrink-0 items-center gap-[3px]"
    role="img"
    :aria-label="`风险刻度：${grade ?? '还没有分析'}`"
    :data-grade="grade ?? 'none'"
  >
    <span
      v-for="index in 5"
      :key="index"
      class="rounded-[1px] transition-colors duration-150"
      :class="size === 'sm' ? 'h-[5px] w-[9px]' : 'h-[6px] w-[11px]'"
      :style="
        unknown
          ? { border: '1px dashed var(--border-strong, var(--border))', background: 'transparent' }
          : { background: index <= filled ? tone : 'var(--secondary)' }
      "
      aria-hidden="true"
    />
  </span>
</template>
