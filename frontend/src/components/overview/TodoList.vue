<script setup lang="ts">
/**
 * 待办：接口只返回不为 0 的项，逐条可点去对应的列表。空了就说明现在没有积压的事。
 */
import { ChevronRight, ListChecks } from '@lucide/vue'
import { useRouter } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import type { OverviewTodoItem } from '@/lib/types/overview'

defineProps<{ todo: OverviewTodoItem[] }>()
const router = useRouter()
</script>

<template>
  <ul v-if="todo.length" class="flex flex-col -my-1" data-overview-todo>
    <li v-for="item in todo" :key="item.key">
      <button
        type="button"
        class="-mx-2 flex items-center gap-3 rounded-sm px-2 py-2.5 text-left transition-colors duration-150 hover:bg-muted"
        :title="`去处理：${item.label}`"
        @click="router.push(item.to)"
      >
        <span class="min-w-0 flex-1 truncate text-sm text-foreground">{{ item.label }}</span>
        <span class="num shrink-0 text-2xl font-semibold tracking-tight text-foreground">{{ item.value }}</span>
        <ChevronRight :size="16" :stroke-width="1.75" class="shrink-0 text-line-strong" aria-hidden="true" />
      </button>
    </li>
  </ul>
  <EmptyState
    v-else
    :icon="ListChecks"
    title="没有积压的待办"
    description="有待复核的线索、还没分析的项目或缺数据要补时，会列在这里。"
  />
</template>
