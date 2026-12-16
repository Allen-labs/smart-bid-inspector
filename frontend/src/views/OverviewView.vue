<script setup lang="ts">
/**
 * 总览指挥台：先看态势（核心数字与等级构成），再看重点、待办、特征与运行。
 * 所有数字与状态来自 GET /api/overview，接口没有的字段不造。
 */
import { FolderKanban } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import MetricBand from '@/components/overview/MetricBand.vue'
import PriorityProjects from '@/components/overview/PriorityProjects.vue'
import RecentRuns from '@/components/overview/RecentRuns.vue'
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
      <ErrorNotice v-if="error" :error="error" @retry="refetch()" />

      <div v-else-if="isPending" class="flex flex-col gap-4" aria-hidden="true">
        <Skeleton class="h-[260px] w-full rounded-[18px]" />
        <div class="grid gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,1fr)]">
          <Skeleton class="h-80 w-full" />
          <Skeleton class="h-80 w-full" />
        </div>
        <Skeleton class="h-64 w-full" />
      </div>

      <EmptyState
        v-else-if="isEmpty"
        :icon="FolderKanban"
        title="还没有项目"
        description="新建项目、上传招标与投标文件并开始分析后，这里会形成项目风险与线索态势。"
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
          <Panel title="重点关注项目" description="按标中与标前较高风险排序，待复核数量并列显示" fill>
            <PriorityProjects :projects="projects" />
          </Panel>
          <Panel title="待办事项" description="复核、补料与尚未分析的项按类别归集" fill>
            <TodoList :todo="snapshot.todo" />
          </Panel>
        </section>

        <section class="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(320px,1fr)]" aria-label="特征与运行">
          <Panel title="特征命中分布" description="标前与标中各类特征命中线索数；未分析项目单独标注" fill>
            <TraitHits :mid="snapshot.categories" :pre="snapshot.pre_categories ?? []" :top-rules="snapshot.top_rules" />
          </Panel>
          <div class="flex min-w-0 flex-col gap-4">
            <Panel title="运行状态" description="进行中的步骤与已用时间；空闲时保留最近完成" fill>
              <RunningAnalyses :running="snapshot.running" :recent="recent" />
            </Panel>
            <Panel title="最近完成" description="最近完成的各类分析" flush>
              <div class="px-4 py-3">
                <RecentRuns :recent="recent" />
              </div>
            </Panel>
          </div>
        </section>
      </template>
    </div>
  </AppShell>
</template>