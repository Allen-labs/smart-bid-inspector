<script setup lang="ts">
/**
 * 待办：接口只返回不为 0 的项，逐条可点去对应的列表。
 * 每一类配一个图标与语气色：复核用琥珀、没分析用藏青、缺数据用灰；
 * 空了就说明现在没有积压的事。
 */
import { ChevronRight, CircleAlert, FilePlus2, ListChecks, ScanSearch } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import type { OverviewTodoItem } from '@/lib/types/overview'

const props = defineProps<{ todo: OverviewTodoItem[] }>()
const router = useRouter()

const META: Record<string, { icon: typeof ListChecks; tone: string; hint: string }> = {
  review: { icon: ScanSearch, tone: 'text-grade-suspect', hint: '确认、排除或转待核实' },
  unanalysed: { icon: FilePlus2, tone: 'text-primary', hint: '材料已齐但还没跑分析' },
  missing: { icon: CircleAlert, tone: 'text-muted-foreground', hint: '有一类线索缺数据，没有查' },
  materials: { icon: FilePlus2, tone: 'text-muted-foreground', hint: '还没有上传材料' },
}

const rows = computed(() =>
  props.todo.map((item) => ({ ...item, meta: META[item.key] ?? { icon: ListChecks, tone: 'text-muted-foreground', hint: '' } })),
)
const total = computed(() => rows.value.reduce((sum, row) => sum + row.value, 0))
</script>

<template>
  <div v-if="rows.length" class="flex h-full flex-col">
    <p class="mb-3 text-[13px] leading-[1.7] text-muted-foreground">
      共 <span class="num font-medium text-foreground">{{ total }}</span> 项待处理，按类别分开列。
    </p>
    <ul class="flex flex-1 flex-col justify-start gap-1" data-overview-todo>
      <li v-for="item in rows" :key="item.key">
        <button
          type="button"
          class="-mx-2 flex w-[calc(100%+1rem)] items-center gap-3 rounded-sm px-2 py-3.5 text-left transition-colors duration-150 hover:bg-muted"
          :title="`去处理：${item.label}`"
          @click="router.push(item.to)"
        >
          <span class="flex size-9 shrink-0 items-center justify-center rounded-sm bg-muted">
            <component :is="item.meta.icon" class="size-4" :class="item.meta.tone" :stroke-width="1.75" aria-hidden="true" />
          </span>
          <span class="flex min-w-0 flex-1 flex-col gap-0.5">
            <span class="truncate text-[13px] font-medium text-foreground">{{ item.label }}</span>
            <span class="truncate text-xs text-foreground-3">{{ item.meta.hint }}</span>
          </span>
          <span class="num shrink-0 text-xl font-semibold tracking-tight text-foreground">{{ item.value }}</span>
          <ChevronRight class="size-4 shrink-0 text-line-strong" :stroke-width="1.75" aria-hidden="true" />
        </button>
      </li>
    </ul>
    <RouterLink
      to="/projects?status=reviewing"
      class="mt-auto flex items-center justify-between gap-2 border-t border-border pt-3 text-xs font-medium text-primary transition-colors duration-150 hover:text-primary/80"
    >
      去项目列表逐项处理
      <ChevronRight class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
    </RouterLink>
  </div>
  <EmptyState
    v-else
    :icon="ListChecks"
    title="没有积压的待办"
    description="有待复核的线索、还没分析的项目或缺数据要补时，会列在这里。"
  />
</template>
