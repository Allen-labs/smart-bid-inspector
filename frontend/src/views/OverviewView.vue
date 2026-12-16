<script setup lang="ts">
/**
 * 总览：态势指标 + 重点关注 + 待办 + 特征 + 运行。
 */
import { FolderKanban } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import MetricBand from '@/components/overview/MetricBand.vue'
import PriorityProjects from '@/components/overview/PriorityProjects.vue'
import RunningAnalyses from '@/components/overview/RunningAnalyses.vue'
import TodoList from '@/components/overview/TodoList.vue'
import TraitHits from '@/components/overview/TraitHits.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useOverviewData } from '@/composables/useOverviewData'
import AppShell from '@/layouts/AppShell.vue'
import type { OverviewProjectRow } from '@/lib/types/overview'

const { data, isPending, error, refetch } = useOverviewData()
const snapshot = computed(() => data.value ?? null)
const projects = computed(() => snapshot.value?.projects ?? [])
const isEmpty = computed(() => !isPending.value && !error.value && projects.value.length === 0)

const currentProject = computed<OverviewProjectRow | null>(() => {
  const running = new Set((snapshot.value?.running ?? []).map((item) => item.project_id))
  return [...projects.value].sort(
    (a, b) =>
      Number(running.has(b.id)) - Number(running.has(a.id)) ||
      Number(b.pending_count > 0) - Number(a.pending_count > 0) ||
      b.pending_count - a.pending_count ||
      b.clue_count - a.clue_count,
  )[0] ?? null
})

const recent = computed(() =>
  [...(snapshot.value?.recent ?? [])].sort((a, b) => new Date(b.finished_at).getTime() - new Date(a.finished_at).getTime()),
)
</script>

<template>
  <AppShell>
    <div class="flex min-w-0 flex-col gap-5">
      <header class="flex flex-wrap items-center justify-between gap-3">
        <h1 class="font-display text-[24px] leading-tight font-semibold tracking-tight text-foreground">风险总览</h1>
        <RouterLink
          v-if="currentProject"
          :to="`/projects/${currentProject.id}/analysis`"
          class="inline-flex h-9 items-center rounded-lg bg-primary px-4 text-[13px] font-medium text-primary-foreground transition-colors hover:bg-primary-hover"
        >
          继续处理
        </RouterLink>
        <RouterLink v-else to="/projects/new" class="inline-flex h-9 items-center rounded-lg bg-primary px-4 text-[13px] font-medium text-primary-foreground">
          新建项目
        </RouterLink>
      </header>

      <ErrorNotice v-if="error" :error="error" @retry="refetch()" />

      <div v-else-if="isPending" class="flex flex-col gap-4" aria-hidden="true">
        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Skeleton v-for="n in 4" :key="n" class="h-[124px] w-full" />
        </div>
        <div class="grid gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,1fr)]">
          <Skeleton class="h-80 w-full" />
          <Skeleton class="h-80 w-full" />
        </div>
      </div>

      <EmptyState
        v-else-if="isEmpty"
        :icon="FolderKanban"
        title="还没有项目"
        description="新建项目、上传招标与投标文件并开始分析。"
      >
        <Button size="lg" as-child>
          <RouterLink to="/projects/new">新建项目</RouterLink>
        </Button>
      </EmptyState>

      <template v-else-if="snapshot">
        <MetricBand
          :metrics="snapshot.metrics"
          :grades="snapshot.grades"
          :generated-at="snapshot.generated_at"
          :current-project-id="currentProject?.id"
        />

        <section class="grid min-w-0 items-stretch gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,1fr)]" aria-label="优先工作">
          <Panel title="重点关注项目" fill>
            <PriorityProjects :projects="projects" />
          </Panel>
          <Panel title="待办事项" fill>
            <TodoList :todo="snapshot.todo" />
          </Panel>
        </section>

        <section class="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,1fr)]" aria-label="特征与运行">
          <Panel title="特征命中" fill>
            <TraitHits :mid="snapshot.categories" :pre="snapshot.pre_categories ?? []" :top-rules="snapshot.top_rules" />
          </Panel>
          <Panel title="运行状态" fill>
            <RunningAnalyses :running="snapshot.running" :recent="recent" />
          </Panel>
        </section>
      </template>
    </div>
  </AppShell>
</template>