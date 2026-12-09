<script setup lang="ts">
/**
 * 九类特征的命中分布：每一类一行，条长是这类命中的线索数。
 * 已分析的显示条与数字；未分析的用虚线框，写明缺什么。点一行去规则库的对应位置。
 */
import { computed, onMounted, ref } from 'vue'


export interface CategoryRow {
  key: string
  label: string
  hits: number
  unanalysed?: boolean
  /** 未分析时缺什么 */
  hint?: string | null
}

const props = withDefaults(defineProps<{ rows: CategoryRow[]; max?: number; onDark?: boolean }>(), { max: 0, onDark: false })
const emit = defineEmits<{ select: [row: CategoryRow] }>()

const top = computed(() => props.max || Math.max(1, ...props.rows.map((row) => row.hits)))
const widthOf = (row: CategoryRow) => `${Math.max(row.hits ? 6 : 0, Math.round((row.hits / top.value) * 100))}%`

// 进入时条形依次长出来
const grown = ref(false)
onMounted(() => {
  requestAnimationFrame(() => {
    grown.value = true
  })
})
</script>

<template>
  <ul class="flex flex-col gap-2" data-category-bars>
    <li v-for="(row, index) in rows" :key="row.key">
      <button
        type="button"
        class="group grid w-full grid-cols-[88px_1fr_52px] items-center gap-3 rounded-sm px-1 py-0.5 text-left transition-colors duration-150 hover:bg-muted/70"
        :title="row.unanalysed ? row.hint ?? '未分析' : `${row.label}：${row.hits} 条线索`"
        @click="emit('select', row)"
      >
        <span class="truncate text-[13px]" :class="onDark ? 'text-ink-text' : 'text-foreground'">{{ row.label }}</span>
        <span class="relative block h-5">
          <span
            v-if="!row.unanalysed"
            class="absolute inset-y-1 left-0 rounded-xs transition-[width] duration-700"
            :class="onDark ? 'bg-signal' : 'bg-primary'"
            :style="{ width: grown ? widthOf(row) : '0%', transitionDelay: `${index * 45}ms` }"
          />
          <span v-else class="absolute inset-y-1 left-0 w-full rounded-xs border border-dashed" :class="onDark ? 'border-ink-border' : 'border-line-strong'" />
          <!-- 刻度：四等分的细线 -->
          <span v-if="!onDark" class="pointer-events-none absolute inset-0" aria-hidden="true">
            <i v-for="tick in [25, 50, 75]" :key="tick" class="absolute inset-y-0 w-px bg-border/70" :style="{ left: `${tick}%` }" />
          </span>
        </span>
        <span class="num text-right text-[13px] tabular-nums" :class="row.unanalysed ? (onDark ? 'text-ink-text-dim' : 'text-muted-foreground') : onDark ? 'text-ink-text' : 'text-foreground'">
          {{ row.unanalysed ? '未分析' : row.hits }}
        </span>
      </button>
    </li>
  </ul>
</template>
