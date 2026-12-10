<script setup lang="ts">
/**
 * 风险等级环：一只刻度盘。环色、弧长两重编码，不只靠颜色。
 * 环走四分之三圈、留一个缺口，弧长表示等级轻重，不是百分比。
 * 未发现异常是整圈的绿环；暂无法评级是一圈虚线。
 * 标中的五档与标前的三档（重点关注、疑似风险、未发现异常）都认，轻重相同的弧长相同。
 * 小尺寸只当表盘用，环里不放文字——等级名由旁边的标签写，环内放字会压到弧线。
 */
import { computed } from 'vue'

import { TENDER_GRADE_TONE, gradeTone } from '@/lib/grades'
import type { RiskGrade, TenderGrade } from '@/lib/types/analysis'

const props = withDefaults(
  defineProps<{
    grade: RiskGrade | TenderGrade | null
    size?: number
    /** 中间的小字；给了就显示在等级上方 */
    caption?: string
    /** 画在深色屏上 */
    onDark?: boolean
  }>(),
  { size: 72, caption: '', onDark: false },
)

/** 弧长占整圈的比例 */
const SWEEP: Record<string, number> = {
  重点核查: 0.75,
  重点关注: 0.75,
  疑似异常: 0.56,
  疑似风险: 0.56,
  一般关注: 0.38,
  暂无法评级: 0,
  未发现异常: 1,
}
const STROKE = computed(() => Math.max(4, Math.round(props.size / 12)))

const tone = computed(() =>
  props.grade && props.grade in TENDER_GRADE_TONE ? TENDER_GRADE_TONE[props.grade as TenderGrade] : gradeTone(props.grade),
)
const sweep = computed(() => (props.grade ? (SWEEP[props.grade] ?? 0) : 0))
const dashed = computed(() => props.grade === '暂无法评级' || !props.grade)
const color = computed(() => (props.onDark ? `var(--scope-${tone.value})` : `var(--tone-${tone.value})`))
const track = computed(() => (props.onDark ? 'var(--ink-border)' : 'var(--secondary)'))
const c = computed(() => props.size / 2)
const r = computed(() => c.value - STROKE.value / 2 - (props.size >= 60 ? 5 : 0))
const circ = computed(() => 2 * Math.PI * r.value)

const ticks = computed(() => {
  if (props.size < 60) return []
  const outer = c.value - 1
  const inner = c.value - 4
  return Array.from({ length: 24 }, (_, index) => {
    const angle = (index * Math.PI * 2) / 24 - Math.PI / 2
    return { x1: c.value + inner * Math.cos(angle), y1: c.value + inner * Math.sin(angle), x2: c.value + outer * Math.cos(angle), y2: c.value + outer * Math.sin(angle) }
  })
})

/** 环内的等级字：按内圈净宽与字数定字号，四到五个字也放得下，不会压到弧线 */
const large = computed(() => props.size >= 100)
const short = computed(() => props.grade ?? '未分析')
const gradeSize = computed(() => {
  if (!large.value) return 0
  // 内圈净宽 = 内圆直径 - 描边 - 两侧留白（各 14px）：五个字也放得下，且离弧线有余量
  const inner = 2 * (r.value - STROKE.value / 2) - 28
  const chars = [...short.value].length || 1
  return Math.max(9, Math.min(16, Math.floor(inner / chars)))
})
</script>

<template>
  <div
    class="relative inline-flex shrink-0 items-center justify-center"
    :style="{ width: `${size}px`, height: `${size}px` }"
    role="img"
    :aria-label="`风险等级：${grade ?? '还没有分析'}`"
  >
    <svg :viewBox="`0 0 ${size} ${size}`" class="absolute inset-0 size-full">
      <g :stroke="onDark ? 'var(--ink-border)' : 'var(--border)'" stroke-width="1">
        <line v-for="(tick, index) in ticks" :key="index" v-bind="tick" :opacity="index % 6 === 0 ? 1 : 0.45" />
      </g>
      <g :transform="`rotate(-90 ${c} ${c})`">
        <circle :cx="c" :cy="c" :r="r" fill="none" :stroke="track" :stroke-width="dashed ? 0 : STROKE" />
        <circle
          v-if="dashed && grade === '暂无法评级'"
          :cx="c"
          :cy="c"
          :r="r"
          fill="none"
          :stroke="color"
          :stroke-width="2"
          stroke-dasharray="3 5"
        />
        <circle
          v-else-if="sweep > 0"
          :cx="c"
          :cy="c"
          :r="r"
          fill="none"
          :stroke="color"
          :stroke-width="STROKE"
          stroke-linecap="round"
          :stroke-dasharray="`${circ * sweep} ${circ}`"
          class="ring-draw"
          :style="{ '--ring-circ': `${circ}` }"
        />
      </g>
    </svg>
    <div class="relative flex max-w-full flex-col items-center gap-1 text-center leading-none" :class="onDark ? 'text-ink-text' : 'text-foreground'">
      <span v-if="caption" class="whitespace-nowrap text-[11px] leading-tight" :class="onDark ? 'text-ink-text-dim' : 'text-muted-foreground'">{{ caption }}</span>
      <template v-if="large">
        <span class="font-semibold whitespace-nowrap" :style="{ color, fontSize: `${gradeSize}px` }">{{ short }}</span>
      </template>
      <!-- 小尺寸只放插槽内容（或什么都不放）：4–5 个字的等级名放不进小环，会压弧线 -->
      <slot v-else />
    </div>
  </div>
</template>

<style scoped>
.ring-draw {
  animation: ring-draw 700ms var(--ease-out) both;
}
@keyframes ring-draw {
  from {
    stroke-dashoffset: var(--ring-circ);
  }
  to {
    stroke-dashoffset: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .ring-draw {
    animation: none;
  }
}
</style>
