<script setup lang="ts">
/**
 * 总览：指挥台。打开系统第一眼看清全局——多少项目、风险怎么分布、哪几类线索最多、
 * 正在分析什么、智能体最近做了什么、还有什么待办。
 * 所有数字与状态来自 GET /api/overview（按当前用户的数据范围过滤）；
 * 有分析在跑时每两秒刷新，空闲时三十秒刷新一次。
 */
import { FolderKanban, Plus } from '@lucide/vue'
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import PageHeader from '@/components/common/PageHeader.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import AgentPulse from '@/components/overview/AgentPulse.vue'
import CategoryHits from '@/components/overview/CategoryHits.vue'
import GradeDistribution from '@/components/overview/GradeDistribution.vue'
import MetricBand from '@/components/overview/MetricBand.vue'
import ProjectTable from '@/components/overview/ProjectTable.vue'
import RecentRuns from '@/components/overview/RecentRuns.vue'
import RunningAnalyses from '@/components/overview/RunningAnalyses.vue'
import TodoList from '@/components/overview/TodoList.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useOverviewData } from '@/composables/useOverviewData'
import AppShell from '@/layouts/AppShell.vue'
import { formatTime } from '@/lib/format'

const { data, isPending, error, refetch } = useOverviewData()

const snapshot = computed(() => data.value ?? null)
const projects = computed(() => snapshot.value?.projects ?? [])
/** 一个项目都没有：给体面的空态，不摆一排 0 */
const isEmpty = computed(() => !isPending.value && !error.value && projects.value.length === 0)

/** 最需要看的一个项目：等级最重、线索最多；只随本地的“只读不写”判断，不额外请求 */
const GRADE_ORDER = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
const focusProject = computed(() => {
  const ranked = [...projects.value].sort((a, b) => {
    const gradeDiff = GRADE_ORDER.indexOf(a.grade ?? '') - GRADE_ORDER.indexOf(b.grade ?? '')
    if (gradeDiff !== 0) return gradeDiff
    return b.clue_count - a.clue_count
  })
  const first = ranked[0]
  if (!first || !first.grade || first.grade === '未发现异常') return null
  return {
    id: first.id,
    name: first.name,
    grade: first.grade,
    clue_count: first.clue_count,
    industry_name: first.industry_name ?? null,
  }
})

/** 风险等级分布点选的筛选：点同一档取消，点别的换档；筛选时把项目全景带到眼前 */
const gradeFilter = ref<string | null>(null)
const tableAnchor = ref<HTMLElement | null>(null)
function toggleGrade(grade: string) {
  const applying = gradeFilter.value !== grade
  gradeFilter.value = applying ? grade : null
  if (applying) tableAnchor.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <AppShell>
    <PageHeader
      title="总览"
      description="项目全景、风险分布与智能体近况；数字都来自各项目最近一次分析。"
    >
      <template #actions>
        <Button as-child>
          <RouterLink to="/projects/new">
            <Plus :size="16" :stroke-width="1.75" />
            新建项目
          </RouterLink>
        </Button>
      </template>
      <template v-if="snapshot" #meta>
        <p class="text-xs text-foreground-3">数据截至 <span class="num">{{ formatTime(snapshot.generated_at) }}</span></p>
      </template>
    </PageHeader>

    <ErrorNotice v-if="error" :error="error" @retry="refetch()" />

    <!-- 加载：按版式给骨架，不写“加载中” -->
    <div v-else-if="isPending" class="flex flex-col gap-4" aria-hidden="true">
      <section class="panel p-0">
        <div class="grid grid-cols-2 lg:grid-cols-5">
          <div v-for="index in 5" :key="index" class="flex flex-col gap-2.5 px-6 py-5">
            <Skeleton class="h-3 w-14" />
            <Skeleton class="h-9 w-20" />
            <Skeleton class="h-3 w-32 max-w-full" />
          </div>
        </div>
      </section>
      <section class="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div class="panel p-5 xl:col-span-4"><Skeleton class="h-56 w-full" /></div>
        <div class="panel p-5 xl:col-span-5"><Skeleton class="h-56 w-full" /></div>
        <div class="panel p-5 xl:col-span-3"><Skeleton class="h-56 w-full" /></div>
      </section>
      <section class="panel p-5"><Skeleton class="h-24 w-full" /></section>
      <section class="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div class="panel p-5 xl:col-span-4"><Skeleton class="h-32 w-full" /></div>
        <div class="panel p-5 xl:col-span-8">
          <Skeleton v-for="row in 4" :key="row" class="mt-2.5 h-6 w-full first:mt-0" />
        </div>
      </section>
      <section class="panel p-5">
        <Skeleton v-for="row in 5" :key="row" class="mt-2.5 h-10 w-full first:mt-0" />
      </section>
    </div>

    <!-- 空：一个项目都没有 -->
    <EmptyState
      v-else-if="isEmpty"
      :icon="FolderKanban"
      title="还没有项目"
      description="新建项目、上传招标与投标文件并开始分析后，这里会给出风险分布、线索最多的特征与智能体的近况。"
    >
      <Button size="lg" as-child>
        <RouterLink to="/projects/new">
          <Plus :size="16" :stroke-width="1.75" />
          新建项目
        </RouterLink>
      </Button>
    </EmptyState>

    <div v-else class="flex flex-col gap-4">
      <!-- 一、指标带：左主（需要优先处理）右辅（规模与工作量） -->
      <div class="rise">
        <MetricBand :metrics="snapshot?.metrics ?? []" :grades="snapshot?.grades ?? []" />
      </div>

      <!-- 二、风险分布 · 九类命中 · 正在分析：三栏等高，底部对齐 -->
      <div class="rise grid grid-cols-1 items-stretch gap-4 xl:grid-cols-12" style="animation-delay: 60ms">
        <Panel
          fill
          class="xl:col-span-4"
          title="风险等级分布"
          description="每个项目按最近一次分析的风险等级计一次"
        >
          <GradeDistribution :grades="snapshot?.grades ?? []" :selected="gradeFilter" @select="toggleGrade" />
        </Panel>
        <Panel
          fill
          class="xl:col-span-5"
          title="九类特征命中"
          description="各项目最近一次分析命中的线索数"
        >
          <CategoryHits :categories="snapshot?.categories ?? []" :top-rules="snapshot?.top_rules ?? []" />
        </Panel>
        <Panel fill class="xl:col-span-3" title="正在分析" description="有分析在跑时每两秒自动刷新">
          <RunningAnalyses :running="snapshot?.running ?? []" :recent="snapshot?.recent ?? []" :focus="focusProject" />
        </Panel>
      </div>

      <!-- 三、智能体近况（全站唯一用慧眼金的区块） -->
      <!-- 此分支里错误与加载都已排除，snapshot 一定有值 -->
      <div class="rise" style="animation-delay: 120ms">
        <AgentPulse :agent="snapshot!.agent" />
      </div>

      <!-- 四、待办 · 最近完成 -->
      <div class="rise grid grid-cols-1 items-stretch gap-4 xl:grid-cols-12" style="animation-delay: 180ms">
        <Panel fill class="xl:col-span-4" title="待办" description="只列不为 0 的项">
          <TodoList :todo="snapshot?.todo ?? []" />
        </Panel>
        <Panel fill class="xl:col-span-8" title="最近完成" description="同一项目只列最新一次；点一条回到那个项目的分析">
          <RecentRuns :recent="snapshot?.recent ?? []" />
        </Panel>
      </div>

      <!-- 五、项目全景表 -->
      <div ref="tableAnchor" class="rise scroll-mt-20" style="animation-delay: 240ms">
        <Panel flush title="项目全景" description="按最近分析时间从近到远；点风险等级分布里的一档可只看那一档">
          <ProjectTable
            :projects="projects"
            :grade-filter="gradeFilter"
            @clear-filter="gradeFilter = null"
          />
        </Panel>
      </div>
    </div>
  </AppShell>
</template>

<style scoped>
/* 逐段进入：淡入上移，每段延迟 60 毫秒 */
.rise {
  opacity: 0;
  animation: rise-in 340ms var(--ease-out) forwards;
}
@keyframes rise-in {
  from {
    opacity: 0;
    transform: translateY(12px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
@media (prefers-reduced-motion: reduce) {
  .rise {
    animation: none;
    opacity: 1;
  }
}
</style>
