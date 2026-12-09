<script setup lang="ts">
/**
 * 外部智能体接入：名称、说明、是否已连接，开关切换。
 */
import { useMutation, useQueryClient } from '@tanstack/vue-query'

import { Switch } from '@/components/ui/switch'
import { agentSource } from '@/lib/data'
import type { ExternalAgent } from '@/lib/types/agent'

defineProps<{ agents: ExternalAgent[]; canConfigure: boolean }>()

const queryClient = useQueryClient()

const toggleMutation = useMutation({
  mutationFn: ({ id, connected }: { id: string; connected: boolean }) => agentSource.toggleExternalAgent(id, connected),
  onSuccess: async () => {
    await queryClient.invalidateQueries({ queryKey: ['agent', 'workbench'] })
  },
})
</script>

<template>
  <ul class="divide-y divide-border">
    <li v-for="agent in agents" :key="agent.id" class="flex items-start justify-between gap-4 px-5 py-4">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="text-sm font-medium text-foreground">{{ agent.name }}</h3>
          <span
            :class="[
              'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium',
              agent.connected ? 'border-grade-ok-border bg-grade-ok-bg text-grade-ok' : 'border-border bg-muted text-muted-foreground',
            ]"
          >
            <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
            {{ agent.connected ? '已连接' : '未连接' }}
          </span>
        </div>
        <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">{{ agent.description }}</p>
      </div>
      <Switch
        :model-value="agent.connected"
        :disabled="!canConfigure || toggleMutation.isPending.value"
        :aria-label="`${agent.connected ? '断开' : '连接'}${agent.name}`"
        @update:model-value="(value: boolean) => toggleMutation.mutate({ id: agent.id, connected: value })"
      />
    </li>
  </ul>
</template>
