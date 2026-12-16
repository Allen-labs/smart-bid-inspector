<script setup lang="ts">
/**
 * 总览：先回答“先处理什么”，再看风险分布、运行状态与近期明细。
 * 所有数字与状态来自 GET /api/overview；项目矩阵与重复计数不再另起一套表达。
 */
import { FolderKanban } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import Panel from '@/components/common/Panel.vue'
import GradeDistribution from '@/components/overview/GradeDistribution.vue'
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

function shortTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
</script>

<template>
  <AppShell>
    <div class="flex min-w-0 flex-col gap-4">
      <PageHeader title="总览" description="先处理重点项目与待复核线索，再查看风险分布和运行明细。">
        <template #actions>
          <span v-if="snapshot" class="hidden text-xs text-muted-foreground sm:inline">数据截至 {{ shortTime(snapshot.generated_at) }}</span>
          <Button v-if="currentProject" size="sm" as-child>
            <RouterLink :to="`/projects/${currentProject.id}/analysis`">继续处理</RouterLink>
          </Button>
          <Button v-else size="sm" as-child>
            <RouterLink to="/projects/new">新建项目</RouterLink>
          </Button>
        </template>
      </PageHeader>

      <ErrorNotice v-if="error" :error="error" @retry="refetch()" />

      <div v-else-if="isPending" class="flex flex-col gap-4" aria-hidden="true">
        <div class="grid gap-3 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,2fr)]">
          <Skeleton class="h-44 w-full" />
          <Skeleton class="h-44 w-full" />
        </div>
        <div class="grid gap-4 xl:grid-cols-[minmax(0,1.34fr)_minmax(320px,1fr)]">
          <Skeleton class="h-96 w-full" />
          <Skeleton class="h-96 w-full" />
        </div>
        <Skeleton class="h-64 w-full" />
      </div>

      <EmptyState
        v-else-if="isEmpty"
        :icon="FolderKanban"
        title="还没有项目"
        description="新建项目、上传招标与投标文件并开始分析后，这里会列出需要优先处理的项目与待复核线索。"
      >
        <Button size="lg" as-child>
          <RouterLink to="/projects/new">新建项目</RouterLink>
        </Button>
      </EmptyState>

      <template v-else-if="snapshot">
        <MetricBand :metrics="snapshot.metrics" :grades="snapshot.grades" />

        <section class="grid min-w-0 items-stretch gap-4 xl:grid-cols-[minmax(0,1.34fr)_minmax(320px,1fr)]" aria-label="优先工作">
          <Panel title="重点项目" description="按标中与标前较高风险排序，待复核数量一并列出" fill>
            <PriorityProjects :projects="projects" />
          </Panel>
          <Panel title="待办与复核" description="按工作类型进入对应列表，不重复展开项目" fill>
            <TodoList :todo="snapshot.todo" />
          </Panel>
        </section>

        <section class="grid min-w-0 items-stretch gap-4 xl:grid-cols-[minmax(0,1.34fr)_minmax(320px,1fr)]" aria-label="风险与运行">
          <Panel title="风险等级分布" description="各项目最近一次分析；没有结果的项目不计入" fill>
            <GradeDistribution :grades="snapshot.grades" />
          </Panel>
          <Panel title="运行状态" description="进行中的步骤与已用时间；空闲时保留最近完成" fill>
            <RunningAnalyses :running="snapshot.running" :recent="recent" />
          </Panel>
        </section>

        <details class="panel group min-w-0">
          <summary class="flex min-h-12 cursor-pointer list-none flex-wrap items-center justify-between gap-2 px-5 py-3.5 marker:hidden">
            <span>
              <span class="text-[15px] font-semibold text-foreground">更多明细</span>
              <span class="ml-3 text-xs text-muted-foreground">特征命中与最近完成，需要时展开</span>
            </span>
            <span class="text-xs font-medium text-primary group-open:hidden">展开</span>
            <span class="hidden text-xs font-medium text-primary group-open:inline">收起</span>
          </summary>
          <div class="grid gap-5 border-t border-border px-5 py-4">
            <TraitHits :mid="snapshot.categories" :pre="snapshot.pre_categories ?? []" :top-rules="snapshot.top_rules" />
            <div>
              <h3 class="mb-2 text-[13px] font-semibold text-foreground">最近完成</h3>
              <RecentRuns :recent="recent" />
            </div>
          </div>
        </details>
      </template>
    </div>
  </AppShell>
</template>
