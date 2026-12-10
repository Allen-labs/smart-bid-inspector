<script setup lang="ts">
/**
 * 风险等级分布：五档各一行，条长是这一档的项目数，条色用该档的既有等级色。
 * 点一行（或再点一次）通知外层筛选项目全景；选中行用主色浅底标出。
 * 五档全部列出——接口返回的五档是固定的，0 也如实显示，不藏行。
 */
import { computed, onMounted, ref } from 'vue'

import { gradeTone } from '@/lib/grades'
import type { OverviewGradeCount } from '@/lib/types/overview'

const props = defineProps<{ grades: OverviewGradeCount[]; selected: string | null }>()
const emit = defineEmits<{ select: [grade: string] }>()

/** 每档的实色：条形与圆点用它，文字用同家族的深色 */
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

const rows = computed(() =>
  props.grades.map((item) => ({ ...item, tone: gradeTone(item.grade) })),
)
const top = computed(() => Math.max(1, ...rows.value.map((row) => row.count)))
const widthOf = (count: number) => `${Math.max(count ? 4 : 0, Math.round((count / top.value) * 100))}%`
const total = computed(() => rows.value.reduce((sum, row) => sum + row.count, 0))

// 进入时条形依次长出来，与全站的条形动效一致
const grown = ref(false)
onMounted(() => {
  requestAnimationFrame(() => {
    grown.value = true
  })
})
</script>

<template>
  <div class="flex flex-col">
    <ul class="flex flex-col gap-1" data-grade-distribution>
      <li v-for="row in rows" :key="row.grade">
        <button
          type="button"
          class="group grid w-full grid-cols-[92px_1fr_36px] items-center gap-3 rounded-sm px-2 py-1.5 text-left transition-colors duration-150 hover:bg-muted/70"
          :class="selected === row.grade ? 'bg-primary-soft' : ''"
          :aria-pressed="selected === row.grade"
          :title="`${row.grade}：${row.count} 个项目${selected === row.grade ? '（再点一次取消筛选）' : ''}`"
          @click="emit('select', row.grade)"
        >
          <span class="flex min-w-0 items-center gap-1.5">
            <span class="size-1.5 shrink-0 rounded-full" :class="TONE_SOLID[row.tone]" aria-hidden="true" />
            <span class="truncate text-[13px] text-foreground">{{ row.grade }}</span>
          </span>
          <span class="relative block h-4">
            <span
              class="absolute inset-y-0.5 left-0 rounded-xs transition-[width] duration-700"
              :class="TONE_SOLID[row.tone]"
              :style="{ width: grown ? widthOf(row.count) : '0%', transitionDelay: `${rows.indexOf(row) * 45}ms` }"
            />
            <span class="pointer-events-none absolute inset-0" aria-hidden="true">
              <i v-for="tick in [25, 50, 75]" :key="tick" class="absolute inset-y-0 w-px bg-border/70" :style="{ left: `${tick}%` }" />
            </span>
          </span>
          <span class="num text-right text-[13px] font-medium tabular-nums" :class="row.count ? TONE_TEXT[row.tone] : 'text-muted-foreground'">
            {{ row.count }}
          </span>
        </button>
      </li>
    </ul>
    <p class="mt-3 border-t border-border pt-3 text-xs text-foreground-3">
      已定级 <span class="num font-medium text-foreground">{{ total }}</span> 个项目；点一个等级可筛选下面的项目全景
    </p>
  </div>
</template>
