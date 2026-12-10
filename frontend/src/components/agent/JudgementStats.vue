<script setup lang="ts">
/**
 * 工作记录的统计：支持、推翻、存疑、转人工确认四个数并排。
 * 点其中一个数，下面的记录只看这一类；再点一次取消。数字来自 /api/assistant/judgements 的真实统计。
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
}

const cells = computed<Cell[]>(() => [
  { key: '支持', label: '支持', value: props.stats.supported, how: '模型意见为支持：最终等级沿用规则等级' },
  { key: '推翻', label: '推翻', value: props.stats.overruled, how: '模型意见为推翻：按融合规则处理，理由留痕' },
  { key: '存疑', label: '存疑', value: props.stats.doubtful, how: '模型意见为存疑：等级先保留，按“下一步核实什么”补材料' },
  { key: 'manual', label: '转人工确认', value: props.stats.manual, how: '模型的结论与理由不一致，不采用标签，转人工确认' },
])

function toggle(key: Cell['key']) {
  emit('select', props.model === key ? 'all' : key)
}
</script>

<template>
  <!-- 右栏不宽：两行两列，每个数的说明一行放得下 -->
  <div class="grid grid-cols-2 gap-px bg-border">
    <button
      v-for="cell in cells"
      :key="cell.key"
      type="button"
      class="group bg-card px-4 py-3 text-left transition-colors duration-150 first:rounded-tl-panel last:rounded-br-panel [&:nth-child(2)]:rounded-tr-panel [&:nth-child(3)]:rounded-bl-panel"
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
        <span class="num text-2xl leading-none font-semibold tracking-tight text-foreground">
          <CountUp :value="cell.value" />
        </span>
        <span class="text-xs text-foreground-3">条</span>
      </span>
      <span class="mt-1 block text-xs leading-[1.6]" :class="model === cell.key ? 'text-foreground' : 'text-foreground-3'">
        {{ cell.how }}
      </span>
    </button>
  </div>
</template>
