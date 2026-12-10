<script setup lang="ts">
/**
 * 最近完成的分析：同一项目同一阶段只留最新一次（重跑过的不重复出现），
 * 一行说清项目、阶段、等级、线索数、模型参与与完成时间。点一条进那个项目的分析页。
 */
import { ChevronRight, History } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import GradePill from '@/components/common/GradePill.vue'
import { formatTime } from '@/lib/format'
import type { OverviewRecentRun } from '@/lib/types/overview'

const props = defineProps<{ recent: OverviewRecentRun[] }>()

/** 同一项目同一阶段只保留最近一次：接口已按时间倒序给，第一次见到的就是最新的 */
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
  <div v-if="rows.length" class="overflow-x-auto" data-overview-recent>
    <table class="w-full min-w-[720px] text-left">
      <thead>
        <tr class="border-b border-border text-xs font-medium text-muted-foreground">
          <th class="pb-2 pr-4 font-medium">项目</th>
          <th class="pb-2 pr-4 font-medium">阶段</th>
          <th class="pb-2 pr-4 font-medium">风险等级</th>
          <th class="pb-2 pr-4 text-right font-medium">线索</th>
          <th class="pb-2 pr-4 font-medium">智能体</th>
          <th class="pb-2 pr-4 font-medium">完成时间</th>
          <th class="w-6 pb-2" aria-hidden="true" />
        </tr>
      </thead>
      <tbody>
        <tr v-for="run in rows" :key="run.run_id" class="group border-b border-border/60 transition-colors duration-150 last:border-0 hover:bg-muted/60">
          <td class="max-w-[360px] py-2.5 pr-4">
            <RouterLink :to="`/projects/${run.project_id}/analysis`" class="flex items-center" :title="`打开「${run.project_name}」的分析`">
              <span class="truncate text-[13px] font-medium text-foreground group-hover:text-primary">{{ run.project_name }}</span>
            </RouterLink>
          </td>
          <td class="py-2.5 pr-4 text-[13px] whitespace-nowrap text-muted-foreground">{{ run.stage_name }}</td>
          <td class="py-2.5 pr-4"><GradePill :grade="run.grade" /></td>
          <td class="num py-2.5 pr-4 text-right text-[13px] text-foreground">{{ run.clue_count }}</td>
          <td class="py-2.5 pr-4 text-[13px] whitespace-nowrap text-muted-foreground">
            <template v-if="run.synthesised"><span class="text-primary">项目级智能研判</span></template>
            <template v-else-if="run.with_model">模型参与</template>
            <template v-else>仅规则比对</template>
          </td>
          <td class="num py-2.5 pr-4 text-[13px] whitespace-nowrap text-muted-foreground">{{ formatTime(run.finished_at) }}</td>
          <td class="py-2.5">
            <RouterLink :to="`/projects/${run.project_id}/analysis`" class="flex items-center" :aria-label="`打开「${run.project_name}」的分析`">
              <ChevronRight class="size-4 text-line-strong transition-colors duration-150 group-hover:text-primary" :stroke-width="1.75" aria-hidden="true" />
            </RouterLink>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <EmptyState
    v-else
    :icon="History"
    title="还没有完成的分析"
    description="分析完成后，最近完成的分析按时间列在这里。"
  />
</template>
