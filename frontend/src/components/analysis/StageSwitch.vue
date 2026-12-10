<script setup lang="ts">
/**
 * 阶段切换：标前看采购文件排他性，标中看投标文件围标串标。
 * 每一项带上这一阶段现在的状态：没有分析、正在分析，或最近一次分析的结论等级。
 */
import type { AnalysisStage } from '@/lib/traits'
import { STAGES } from '@/lib/traits'

export interface StageState {
  /** 没有分析过 */
  never?: boolean
  /** 正在分析 */
  running?: boolean
  /** 最近一次分析的结论等级 */
  grade?: string | null
}

defineProps<{ stage: AnalysisStage; state: Record<AnalysisStage, StageState> }>()

const emit = defineEmits<{ change: [stage: AnalysisStage] }>()

const GRADE_TONE: Record<string, string> = {
  重点核查: 'text-grade-high',
  重点关注: 'text-grade-high',
  疑似异常: 'text-grade-suspect',
  疑似风险: 'text-grade-suspect',
  一般关注: 'text-grade-watch',
  未发现异常: 'text-grade-ok',
  暂无法评级: 'text-grade-pending',
}
</script>

<template>
  <div role="tablist" aria-label="分析阶段" class="inline-flex rounded-md border border-border bg-card p-1 shadow-card">
    <button
      v-for="item in STAGES"
      :key="item.key"
      type="button"
      role="tab"
      :aria-selected="stage === item.key"
      class="flex min-w-[168px] items-center gap-3 rounded-[6px] px-3.5 py-2 text-left transition-colors duration-150"
      :class="stage === item.key ? 'bg-primary-soft' : 'hover:bg-muted/60'"
      @click="emit('change', item.key)"
    >
      <span class="min-w-0 flex-1">
        <span class="block text-xs text-muted-foreground">{{ item.short }}</span>
        <span class="block truncate text-sm font-semibold" :class="stage === item.key ? 'text-primary' : 'text-foreground'">{{ item.name }}</span>
      </span>
      <span
        class="num shrink-0 text-xs font-medium"
        :class="state[item.key]?.grade ? GRADE_TONE[state[item.key].grade!] ?? 'text-muted-foreground' : 'text-muted-foreground'"
      >
        <template v-if="state[item.key]?.running">分析中</template>
        <template v-else-if="state[item.key]?.grade">{{ state[item.key].grade }}</template>
        <template v-else>未分析</template>
      </span>
    </button>
  </div>
</template>
