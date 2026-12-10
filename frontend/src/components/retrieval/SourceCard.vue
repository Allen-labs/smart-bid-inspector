<script setup lang="ts">
import { KeyRound, Pencil, SquarePen } from '@lucide/vue'

import SourceStatus from '@/components/retrieval/SourceStatus.vue'
import { Button } from '@/components/ui/button'
import { formatTime } from '@/lib/format'
import type { RetrievalSource } from '@/lib/types/agent'

// 一个检索源一格：名称、能查到什么、状态、这个状态意味着什么、覆盖范围、上次运行。
// 状态决定卡片上的主操作：需要凭据 → 配置凭据；只能人工查询 → 登记查询结果；可用 → 看结果。
defineProps<{
  source: RetrievalSource
  /** 有配置检索源权限的人可以编辑 */
  canConfigure: boolean
}>()

defineEmits<{ edit: [source: RetrievalSource]; credential: [source: RetrievalSource]; manual: [source: RetrievalSource] }>()
</script>

<template>
  <article class="flex min-w-0 flex-col rounded-md border border-border bg-card p-4 transition-shadow duration-200 hover:shadow-card">
    <header class="flex items-start justify-between gap-2">
      <h4 class="min-w-0 text-sm leading-[1.4] font-medium break-words text-foreground [overflow-wrap:anywhere]" :title="source.name">{{ source.name }}</h4>
      <SourceStatus :status="source.status" />
    </header>

    <p class="mt-2 text-[13px] leading-[1.6] text-foreground">{{ source.provides }}</p>
    <p class="mt-1.5 line-clamp-2 text-xs leading-[1.6] text-muted-foreground" :title="source.detail">{{ source.detail }}</p>

    <footer class="mt-auto border-t border-border pt-3">
      <p class="truncate text-xs leading-[1.6] text-muted-foreground" :title="source.coverage">覆盖：{{ source.coverage }}</p>
      <div class="mt-1.5 flex items-center justify-between gap-2">
        <span class="text-xs text-muted-foreground tabular-nums">
          {{ source.last_run_at ? `上次运行 ${formatTime(source.last_run_at)}` : '尚未运行' }}
        </span>
        <div class="flex items-center gap-1">
          <!-- 需要凭据：直接给配置入口，这是这个状态唯一有意义的下一步 -->
          <Button
            v-if="source.status === 'needs_credentials'"
            variant="outline"
            size="xs"
            :aria-label="`为「${source.name}」配置凭据`"
            @click="$emit('credential', source)"
          >
            <KeyRound :size="13" :stroke-width="1.75" aria-hidden="true" />
            配置凭据
          </Button>
          <!-- 只能人工查询：给登记入口 -->
          <Button
            v-else-if="source.status === 'manual'"
            variant="outline"
            size="xs"
            :aria-label="`登记「${source.name}」的人工查询结果`"
            @click="$emit('manual', source)"
          >
            <SquarePen :size="13" :stroke-width="1.75" aria-hidden="true" />
            登记结果
          </Button>
          <Button
            v-if="canConfigure"
            variant="ghost"
            size="xs"
            :aria-label="`编辑检索源「${source.name}」`"
            @click="$emit('edit', source)"
          >
            <Pencil :size="13" :stroke-width="1.75" aria-hidden="true" />
            编辑
          </Button>
        </div>
      </div>
    </footer>
  </article>
</template>
