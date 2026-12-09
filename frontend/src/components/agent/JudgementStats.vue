<script setup lang="ts">
/**
 * 研判统计：模型支持、推翻、存疑、转人工确认四个数并排，共用一个面板。
 * 点其中一个数，下面的研判记录只看这一类；再点一次取消。
 */
import { computed } from 'vue'

import CountUp from '@/components/viz/CountUp.vue'
import type { JudgementStats as Stats } from '@/lib/types/agent'

export type OpinionFilter = 'all' | '支持' | '推翻' | '存疑' | 'manual'

const props = defineProps<{ stats: Stats; model: OpinionFilter }>()
const emit = defineEmits<{ select: [value: OpinionFilter] }>()

interface Cell {
  key: Exclude<OpinionFilter, 'all'>
  label: string
  value: number
  /** 这个数怎么算的 */
  how: string
  accent: string
}

const cells = computed<Cell[]>(() => [
  { key: '支持', label: '模型支持', value: props.stats.supported, how: '模型意见为支持，最终等级采用规则等级', accent: 'text-grade-ok' },
  { key: '推翻', label: '模型推翻', value: props.stats.overruled, how: '模型意见为推翻：强规则命中只降一级，弱信号不报', accent: 'text-grade-suspect' },
  { key: '存疑', label: '模型存疑', value: props.stats.doubtful, how: '模型意见为存疑：等级先保留，按“下一步核实什么”去补材料', accent: 'text-grade-watch' },
  { key: 'manual', label: '转人工确认', value: props.stats.manual, how: '模型的结论标签与理由不一致，不采用标签，留痕待人工确认', accent: 'text-grade-high' },
])

function toggle(key: Cell['key']) {
  emit('select', props.model === key ? 'all' : key)
}
</script>

<template>
  <div class="grid grid-cols-2 divide-border sm:grid-cols-4 sm:divide-x max-sm:divide-y">
    <button
      v-for="cell in cells"
      :key="cell.key"
      type="button"
      class="group px-5 py-4 text-left transition-colors duration-150 first:rounded-t-panel last:rounded-b-panel sm:first:rounded-l-panel sm:last:rounded-r-panel sm:first:rounded-tr-none sm:last:rounded-tl-none"
      :class="model === cell.key ? 'bg-primary-soft' : 'hover:bg-muted/60'"
      :aria-pressed="model === cell.key"
      :title="cell.how"
      @click="toggle(cell.key)"
    >
      <span class="flex items-baseline justify-between gap-2">
        <span class="text-xs font-medium text-muted-foreground">{{ cell.label }}</span>
        <span
          v-if="stats.total > 0"
          class="num text-[12px] text-foreground-3"
        >{{ Math.round((cell.value / stats.total) * 100) }}%</span>
      </span>
      <span class="mt-1.5 flex items-baseline gap-1.5">
        <span class="text-kpi font-semibold tracking-tight text-foreground">
          <CountUp :value="cell.value" />
        </span>
        <span class="text-xs text-foreground-3">条</span>
      </span>
      <span class="mt-1.5 block text-xs leading-[1.6]" :class="model === cell.key ? 'text-foreground' : 'text-foreground-3'">
        {{ cell.how }}
      </span>
    </button>
  </div>
</template>
