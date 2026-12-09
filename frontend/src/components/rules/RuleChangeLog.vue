<script setup lang="ts">
/**
 * 规则改动留痕：记录时间、操作人、规则名称、变更前后值。
 */
import { ArrowRight, History } from '@lucide/vue'

import EmptyState from '@/components/common/EmptyState.vue'
import Panel from '@/components/common/Panel.vue'
import type { RuleChange } from '@/lib/types/library'

import { CHANGE_ACTION_LABEL, formatRuleTime, sanitizeRuleText } from './ruleLabels'

defineProps<{
  changes: RuleChange[]
}>()
</script>

<template>
  <Panel title="改动记录" :description="`共 ${changes.length} 条留痕`">
    <EmptyState
      v-if="changes.length === 0"
      :icon="History"
      title="暂无规则改动记录"
      description="启停规则或调整阈值后，变更留痕会按时间倒序显示在这里。"
    />

    <ol v-else class="divide-y divide-border">
      <li v-for="item in changes" :key="item.id" class="py-3 first:pt-0 last:pb-0">
        <div class="flex items-center justify-between gap-2 text-xs">
          <span class="font-medium text-foreground">{{ item.actor }}</span>
          <span class="num text-muted-foreground">{{ formatRuleTime(item.at) }}</span>
        </div>
        <div class="mt-1 flex items-baseline gap-1.5 text-xs">
          <span class="num font-medium tracking-[0.04em] text-primary">{{ item.rule_id }}</span>
          <span class="truncate text-foreground">{{ sanitizeRuleText(item.rule_name) }}</span>
        </div>
        <div class="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          <span class="rounded-full bg-muted px-2 py-0.5 text-[12px] font-medium text-foreground">
            {{ CHANGE_ACTION_LABEL[item.action] ?? '规则变更' }}
          </span>
          <span class="num">{{ item.before }}</span>
          <ArrowRight class="size-3 shrink-0" :stroke-width="1.75" />
          <span class="num font-medium text-foreground">{{ item.after }}</span>
        </div>
      </li>
    </ol>
  </Panel>
</template>
