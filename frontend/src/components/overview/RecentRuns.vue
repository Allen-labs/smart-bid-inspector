<script setup lang="ts">
/**
 * 最近完成的分析：同一项目只留最新一次（重跑过的不重复出现），
 * 一行说清项目、阶段、线索数、模型参与与完成时间。
 * 点一条进那个项目的分析页；体检的等级（重点关注等）用体检家族的配色。
 */
import { ChevronRight, History } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import GradePill from '@/components/overview/GradePill.vue'
import { formatTime } from '@/lib/format'
import type { OverviewRecentRun } from '@/lib/types/overview'

const props = defineProps<{ recent: OverviewRecentRun[] }>()

/** 同一项目只保留最近一次：接口已按时间倒序给，第一次见到的就是最新的 */
const rows = computed(() => {
  const seen = new Set<string>()
  return props.recent.filter((run) => {
    const key = `${run.project_id}:${run.stage}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
})
</script>

<template>
  <ul v-if="rows.length" class="flex flex-col" data-overview-recent>
    <li v-for="run in rows" :key="run.run_id" class="border-b border-border/60 last:border-0">
      <RouterLink
        :to="`/projects/${run.project_id}/analysis`"
        class="-mx-2 flex items-center gap-3 rounded-sm px-2 py-2.5 transition-colors duration-150 hover:bg-muted"
        :title="`打开「${run.project_name}」的${run.stage_name}`"
      >
        <span class="min-w-0 flex-1">
          <span class="block truncate text-[13px] font-medium text-foreground">{{ run.project_name }}</span>
          <span class="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
            <span class="shrink-0">{{ run.stage_name }}</span>
            <span class="shrink-0" aria-hidden="true">·</span>
            <span class="num shrink-0">{{ run.clue_count }} 条线索</span>
            <span class="shrink-0" aria-hidden="true">·</span>
            <span class="num shrink-0">{{ formatTime(run.finished_at) }}</span>
            <!-- 模型参与 / 项目级智能研判：这次分析里智能体做了什么，如实标注 -->
            <span
              v-if="run.with_model"
              class="shrink-0 rounded-full border border-border bg-secondary px-1.5 py-px font-medium text-muted-foreground"
            >
              模型参与
            </span>
            <span
              v-if="run.synthesised"
              class="shrink-0 rounded-full border border-primary/20 bg-primary-soft px-1.5 py-px font-medium text-primary"
            >
              项目级智能研判
            </span>
          </span>
        </span>
        <GradePill :grade="run.grade" />
        <ChevronRight class="size-4 shrink-0 text-line-strong" :stroke-width="1.75" aria-hidden="true" />
      </RouterLink>
    </li>
  </ul>
  <EmptyState
    v-else
    :icon="History"
    title="还没有完成的分析"
    description="开始分析后，最近完成的分析按时间列在这里；打开即回到对应线索与原文。"
  />
</template>
