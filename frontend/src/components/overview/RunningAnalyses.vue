<script setup lang="ts">
/**
 * 正在分析：有在跑的分析就列出项目、阶段、当前步骤与已用时长。
 * 时长从接口给的开始时间现算，每秒走一格，不依赖两秒一次的刷新；
 * 没有就给一句安静的空态。
 */
import { CircleDashed } from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import type { OverviewRunning } from '@/lib/types/overview'

const props = defineProps<{ running: OverviewRunning[] }>()

const runningCount = computed(() => props.running.length)

/** 已用秒数每秒在走：与后端同一口径，从开始时间推算 */
const nowTick = ref(Date.now())
let timer: ReturnType<typeof setInterval> | undefined
watch(
  runningCount,
  (count) => {
    if (count > 0) {
      nowTick.value = Date.now()
      timer ??= setInterval(() => {
        nowTick.value = Date.now()
      }, 1000)
    } else if (timer) {
      clearInterval(timer)
      timer = undefined
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})

const elapsedOf = (item: OverviewRunning): number => {
  if (!item.started_at) return item.elapsed
  const started = new Date(item.started_at).getTime()
  if (Number.isNaN(started)) return item.elapsed
  return Math.max(item.elapsed, Math.round((nowTick.value - started) / 1000))
}
/** 42 秒 → 42 秒；5 分 07 秒；1 时 12 分 */
const elapsedText = (seconds: number): string => {
  if (seconds < 60) return `${seconds} 秒`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} 分 ${String(seconds % 60).padStart(2, '0')} 秒`
  return `${Math.floor(seconds / 3600)} 时 ${Math.floor((seconds % 3600) / 60)} 分`
}
</script>

<template>
  <div v-if="running.length" class="flex flex-col gap-2" data-running-analyses>
    <RouterLink
      v-for="item in running"
      :key="item.run_id"
      :to="`/projects/${item.project_id}/analysis`"
      class="flex flex-col gap-1.5 rounded-sm border border-border px-3.5 py-3 transition-colors duration-150 hover:bg-muted/60"
    >
      <span class="flex items-baseline justify-between gap-3">
        <span class="min-w-0 flex-1 truncate text-sm font-medium text-foreground" :title="item.project_name">{{ item.project_name }}</span>
        <span class="num shrink-0 text-xs text-muted-foreground">已用 {{ elapsedText(elapsedOf(item)) }}</span>
      </span>
      <span class="flex items-center gap-2 text-xs text-muted-foreground">
        <span class="shrink-0 rounded-full border border-primary/30 bg-primary-soft px-2 py-px font-medium text-primary">
          {{ item.stage_name }}
        </span>
        <span class="min-w-0 truncate">
          <span class="mr-1.5 inline-block size-1.5 animate-pulse rounded-full bg-primary align-middle" aria-hidden="true" />
          {{ item.step_name || '正在准备' }}
          <template v-if="item.total"> · 第 <span class="num">{{ item.done }}</span> / <span class="num">{{ item.total }}</span> 步</template>
          <template v-else-if="item.done"> · 已完成 <span class="num">{{ item.done }}</span> 步</template>
        </span>
      </span>
    </RouterLink>
  </div>

  <!-- 没有在跑的分析：一句安静的话，不占地方 -->
  <div v-else class="flex flex-col items-center gap-2 py-8 text-center" data-running-empty>
    <CircleDashed class="size-5 text-line-strong" :stroke-width="1.75" aria-hidden="true" />
    <p class="text-sm text-muted-foreground">现在没有正在进行的分析</p>
  </div>
</template>
