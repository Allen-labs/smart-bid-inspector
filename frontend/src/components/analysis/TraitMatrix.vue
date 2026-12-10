<script setup lang="ts">
/**
 * 特征命中：按特征点看这一次分析查出了什么。标中八项、标前七项，每项一块。
 * 命中的写命中几条、涉及谁、有没有法定情形；没命中的写“未命中”；没有分析到的写“未分析”并说明缺什么。
 * 点一块，下面的清单只看这一项；再点一次回到全部。
 */
import { Check, CircleAlert, Gavel, Wrench } from '@lucide/vue'
import { computed } from 'vue'

import type { AnalysisStage, Trait } from '@/lib/traits'

export interface TraitItem {
  id: string
  title: string
  grade: string
  /** 涉及谁：标中是投标人的短名，标前是规则名称 */
  parties: string[]
  statutory: boolean
}

export interface TraitRow {
  trait: Trait
  items: TraitItem[]
  /** 没有分析到：缺什么、怎么补 */
  missing?: { label: string; how: string } | null
}

const props = defineProps<{ stage: AnalysisStage; rows: TraitRow[]; selected: string | null }>()
const emit = defineEmits<{ select: [key: string | null]; fix: [key: string] }>()

/** 两套等级放在一把尺子上比轻重：重点核查与重点关注同重 */
const RANK: Record<string, number> = { 重点核查: 0, 重点关注: 0, 疑似异常: 1, 疑似风险: 1, 一般关注: 2, 未发现异常: 3 }
const rankOf = (grade: string): number => (grade in RANK ? RANK[grade]! : 9)

const GRADE_TONE: Record<string, string> = {
  重点核查: 'text-grade-high',
  重点关注: 'text-grade-high',
  疑似异常: 'text-grade-suspect',
  疑似风险: 'text-grade-suspect',
  一般关注: 'text-grade-watch',
}

const tiles = computed(() =>
  props.rows.map((row) => {
    const top = [...row.items].sort((a, b) => rankOf(a.grade) - rankOf(b.grade))[0]
    const names = [...new Set(row.items.flatMap((item) => item.parties).filter(Boolean))]
    const unanalysed = !row.items.length && Boolean(row.missing)
    return {
      ...row,
      top,
      names,
      unanalysed,
      // 涉及的对象最多列三个，其余的写个数；全称放在悬停提示里
      brief: names.length > 3 ? `${names.slice(0, 3).join(' · ')} 等 ${names.length} 个` : names.join(' · '),
      statutory: row.items.some((item) => item.statutory),
    }
  }),
)

const summary = computed(() => {
  const hit = tiles.value.filter((tile) => tile.items.length)
  return {
    hit: hit.length,
    total: tiles.value.reduce((sum, tile) => sum + tile.items.length, 0),
    unanalysed: tiles.value.filter((tile) => tile.unanalysed).length,
  }
})

function tileClass(tile: (typeof tiles.value)[number]): string {
  if (props.selected === tile.trait.key) return 'border-primary bg-primary-soft'
  if (tile.unanalysed) return 'border-dashed border-line-strong bg-background hover:bg-muted/40'
  if (!tile.items.length) return 'border-border bg-background/60 hover:bg-muted/40'
  return 'border-border bg-card hover:border-line-strong hover:bg-muted/40'
}

function onSelect(tile: (typeof tiles.value)[number]) {
  if (tile.unanalysed) emit('fix', tile.trait.key)
  else emit('select', props.selected === tile.trait.key ? null : tile.trait.key)
}

const noun = computed(() => (props.stage === 'pre' ? '条问题条款' : '条线索'))</script>

<template>
  <div class="flex flex-col gap-3" data-trait-matrix>
    <p class="text-[13px] leading-[1.7] text-muted-foreground">
      {{ stage === 'pre' ? '标前七项特征' : '标中八项特征' }}里有
      <span class="num font-medium text-foreground">{{ summary.hit }}</span> 项特征命中，共
      <span class="num font-medium text-foreground">{{ summary.total }}</span> {{ noun }}
      <template v-if="summary.unanalysed">，另有 <span class="num font-medium text-foreground">{{ summary.unanalysed }}</span> 项因缺数据未分析</template>。
    </p>

    <div class="grid grid-cols-2 gap-3 md:grid-cols-4">
      <button
        v-for="tile in tiles"
        :key="tile.trait.key"
        type="button"
        :aria-pressed="selected === tile.trait.key"
        :title="`${tile.trait.name}：${tile.trait.about}${tile.names.length ? `；涉及 ${tile.names.join('、')}` : ''}`"
        class="flex h-full min-w-0 flex-col rounded-md border px-3.5 py-3 text-left transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        :class="tileClass(tile)"
        @click="onSelect(tile)"
      >
        <span class="flex w-full items-start justify-between gap-2">
          <span class="min-w-0 truncate text-[13.5px] font-semibold" :class="tile.items.length ? 'text-foreground' : 'text-muted-foreground'">{{ tile.trait.name }}</span>
          <span v-if="tile.items.length" class="num shrink-0 text-[20px] leading-none font-semibold tracking-tight" :class="GRADE_TONE[tile.top?.grade ?? ''] ?? 'text-foreground'">
            {{ tile.items.length }}
          </span>
        </span>

        <span v-if="tile.items.length" class="mt-2 w-full truncate text-xs leading-5 text-muted-foreground">{{ tile.brief || '不涉及具体对象' }}</span>
        <span v-else-if="tile.unanalysed" class="mt-2 flex w-full items-center gap-1 text-xs leading-5 text-muted-foreground">
          <CircleAlert :size="12" :stroke-width="1.75" class="shrink-0" aria-hidden="true" />
          <span class="truncate">未分析 · {{ tile.missing?.label ?? '缺数据' }}</span>
        </span>
        <span v-else class="mt-2 flex w-full items-center gap-1 text-xs leading-5 text-muted-foreground">
          <Check :size="12" :stroke-width="2" class="shrink-0 text-grade-ok" aria-hidden="true" />
          未命中
        </span>

        <span v-if="tile.items.length" class="mt-auto flex w-full flex-wrap items-center gap-1 pt-2">
          <span v-if="tile.statutory" class="inline-flex items-center gap-1 rounded-full border border-grade-high-border bg-grade-high-bg px-1.5 py-px text-[11px] font-medium text-grade-high">
            <Gavel :size="10" :stroke-width="1.75" aria-hidden="true" />
            法定情形
          </span>
          <span v-if="tile.top" class="rounded-full bg-muted px-1.5 py-px text-[11px] font-medium text-muted-foreground">{{ tile.top.grade }}</span>
        </span>
        <span v-else-if="tile.unanalysed" class="mt-auto inline-flex w-full items-center gap-1 pt-2 text-[11px] font-medium text-primary">
          <Wrench :size="11" :stroke-width="1.75" aria-hidden="true" />
          补数据
        </span>
      </button>
    </div>
  </div>
</template>
