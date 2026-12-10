<script setup lang="ts">
/**
 * 风险等级分布：上面一个环图，下面五档全宽图例（名称 + 占比条 + 个数）。
 *
 * 环图让“风险是不是集中在最高档”一眼看出：环上每一段是一档，段长按项目数占比；
 * 图例五档全部列出（0 也列出，不藏行），点一档筛选下面的项目全景。
 * 中间的大数字是已定级项目总数。
 */
import { computed, onMounted, ref } from 'vue'

import { gradeTone } from '@/lib/grades'
import type { OverviewGradeCount } from '@/lib/types/overview'

const props = defineProps<{ grades: OverviewGradeCount[]; selected: string | null }>()
const emit = defineEmits<{ select: [grade: string] }>()

const R = 52
const STROKE = 16
const CIRC = 2 * Math.PI * R

const TONE_VAR: Record<string, string> = {
  high: 'var(--tone-high)',
  suspect: 'var(--tone-suspect)',
  watch: 'var(--tone-watch)',
  ok: 'var(--tone-ok)',
  pending: 'var(--tone-pending)',
}
const TONE_SOLID: Record<string, string> = {
  high: 'bg-grade-high-solid',
  suspect: 'bg-grade-suspect-solid',
  watch: 'bg-grade-watch-solid',
  ok: 'bg-grade-ok-solid',
  pending: 'bg-grade-pending-solid',
}
const TONE_TEXT: Record<string, string> = {
  high: 'text-grade-high',
  suspect: 'text-grade-suspect',
  watch: 'text-grade-watch',
  ok: 'text-grade-ok',
  pending: 'text-grade-pending',
}

const rows = computed(() => props.grades.map((item) => ({ ...item, tone: gradeTone(item.grade) })))
const total = computed(() => rows.value.reduce((sum, row) => sum + row.count, 0))
const risky = computed(() =>
  rows.value.filter((row) => row.grade === '重点核查' || row.grade === '疑似异常').reduce((sum, row) => sum + row.count, 0),
)

/** 每段弧的起点偏移与长度：按“重点核查 → 未发现异常”的顺序从 12 点方向顺时针排 */
const arcs = computed(() => {
  let offset = 0
  return rows.value
    .filter((row) => row.count > 0)
    .map((row) => {
      const length = total.value ? (row.count / total.value) * CIRC : 0
      const arc = { ...row, length, offset }
      offset += length
      return arc
    })
})

const shareOf = (count: number) => (total.value ? Math.round((count / total.value) * 100) : 0)

/** 进入时环从 0 长到实际长度、占比条依次长出来 */
const grown = ref(false)
onMounted(() => {
  requestAnimationFrame(() => {
    grown.value = true
  })
})
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- 环图：居中，中间是已定级总数 -->
    <div class="relative mx-auto my-auto shrink-0">
      <svg
        :viewBox="`0 0 ${(R + STROKE) * 2} ${(R + STROKE) * 2}`"
        class="size-[158px] -rotate-90"
        role="img"
        aria-label="风险等级分布"
      >
        <circle :cx="R + STROKE" :cy="R + STROKE" :r="R" fill="none" stroke="var(--border)" :stroke-width="STROKE" opacity="0.5" />
        <circle
          v-for="arc in arcs"
          :key="arc.grade"
          :cx="R + STROKE"
          :cy="R + STROKE"
          :r="R"
          fill="none"
          :stroke="TONE_VAR[arc.tone]"
          :stroke-width="selected === arc.grade ? STROKE + 4 : STROKE"
          :stroke-dasharray="`${grown ? arc.length : 0} ${CIRC}`"
          :stroke-dashoffset="-arc.offset"
          stroke-linecap="butt"
          class="transition-[stroke-dasharray,stroke-width] duration-700"
        />
      </svg>
      <div class="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
        <span class="num text-[34px] leading-none font-semibold tracking-tight text-foreground">{{ total }}</span>
        <span class="mt-1.5 text-xs text-foreground-3">已定级项目</span>
      </div>
    </div>

    <!-- 图例：五档全宽，名称 / 占比条 / 个数 -->
    <ul class="mt-6 flex flex-col gap-1.5">
      <li v-for="row in rows" :key="row.grade">
        <button
          type="button"
          class="flex w-full items-center gap-2.5 rounded-sm px-2 py-[9px] text-left transition-colors duration-150 hover:bg-muted/70"
          :class="selected === row.grade ? 'bg-primary-soft' : ''"
          :aria-pressed="selected === row.grade"
          :title="`${row.grade}：${row.count} 个项目${selected === row.grade ? '（再点一次取消筛选）' : ''}`"
          @click="emit('select', row.grade)"
        >
          <span class="size-2 shrink-0 rounded-full" :class="TONE_SOLID[row.tone]" aria-hidden="true" />
          <span class="w-[84px] shrink-0 truncate text-[13px] text-foreground">{{ row.grade }}</span>
          <span class="relative block h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-muted">
            <span
              class="absolute inset-y-0 left-0 rounded-full transition-[width] duration-700"
              :class="TONE_SOLID[row.tone]"
              :style="{ width: grown ? `${shareOf(row.count)}%` : '0%' }"
            />
          </span>
          <span
            class="num w-6 shrink-0 text-right text-[15px] font-semibold tabular-nums"
            :class="row.count ? TONE_TEXT[row.tone] : 'text-foreground-3'"
          >{{ row.count }}</span>
        </button>
      </li>
    </ul>

    <p class="mt-auto border-t border-border pt-3 text-xs leading-[1.6] text-foreground-3">
      需要优先处理 <span class="num font-medium" :class="risky ? 'text-grade-suspect' : 'text-foreground'">{{ risky }}</span> 个；
      点一个等级可筛选下面的项目全景
    </p>
  </div>
</template>
