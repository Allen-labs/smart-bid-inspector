<script setup lang="ts">
/**
 * 总览：打开系统第一眼看清全局——多少项目、风险怎么分布、标前与标中哪几项特征命中最多、
 * 哪些项目需要优先处理、正在分析什么、还有什么待办。
 * 所有数字与状态来自 GET /api/overview（按当前用户的数据范围过滤）；
 * 有分析在跑时每两秒刷新，空闲时三十秒刷新一次。
 */
import { FolderKanban, Plus } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import PageHeader from '@/components/common/PageHeader.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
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
import { formatTime } from '@/lib/format'

const { data, isPending, error, refetch } = useOverviewData()

const snapshot = computed(() => data.value ?? null)
const projects = computed(() => snapshot.value?.projects ?? [])
/** 一个项目都没有：给体面的空态，不摆一排 0 */
const isEmpty = computed(() => !isPending.value && !error.value && projects.value.length === 0)
</script>

<template>
  <AppShell>
    <PageHeader
      title="总览"
      description="各项目最近一次分析的风险分布、标前与标中的特征命中，以及需要优先处理的项目。"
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

    <!-- 加载：按版式给骨架 -->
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
        <div class="panel p-5 xl:col-span-4"><Skeleton class="h-72 w-full" /></div>
        <div class="panel p-5 xl:col-span-4"><Skeleton class="h-72 w-full" /></div>
        <div class="panel p-5 xl:col-span-4"><Skeleton class="h-72 w-full" /></div>
      </section>
      <section class="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div class="panel p-5 xl:col-span-8"><Skeleton class="h-64 w-full" /></div>
        <div class="panel p-5 xl:col-span-4"><Skeleton class="h-64 w-full" /></div>
      </section>
      <section class="panel p-5"><Skeleton class="h-56 w-full" /></section>
    </div>

    <!-- 空：一个项目都没有 -->
    <EmptyState
      v-else-if="isEmpty"
      :icon="FolderKanban"
      title="还没有项目"
      description="新建项目、上传招标与投标文件并开始分析后，这里会给出风险分布与标前、标中的特征命中。"
    >
      <Button size="lg" as-child>
        <RouterLink to="/projects/new">
          <Plus :size="16" :stroke-width="1.75" />
          新建项目
        </RouterLink>
      </Button>
    </EmptyState>

    <div v-else class="flex flex-col gap-4">
      <!-- 一、指标带：左主（需要优先处理的个数）右辅（规模与工作量） -->
      <div class="rise">
        <MetricBand :metrics="snapshot?.metrics ?? []" :grades="snapshot?.grades ?? []" />
      </div>

      <!-- 二、优先处理 · 风险分布 · 正在分析：三栏等高，底部对齐 -->
      <div class="rise grid grid-cols-1 items-stretch gap-4 xl:grid-cols-12" style="animation-delay: 60ms">
        <Panel fill class="xl:col-span-4" title="优先处理的项目" description="结论为重点核查、疑似异常或重点关注">
          <PriorityProjects :projects="projects" />
        </Panel>
        <Panel fill class="xl:col-span-4" title="标中风险等级分布" description="每个项目按最近一次分析计一次">
          <GradeDistribution :grades="snapshot?.grades ?? []" />
        </Panel>
        <Panel fill class="xl:col-span-4" title="正在分析" description="有分析在跑时每两秒自动刷新">
          <RunningAnalyses :running="snapshot?.running ?? []" :recent="snapshot?.recent ?? []" />
        </Panel>
      </div>

      <!-- 三、特征命中（标前七项、标中八项） · 待办 -->
      <div class="rise grid grid-cols-1 items-stretch gap-4 xl:grid-cols-12" style="animation-delay: 120ms">
        <Panel fill class="xl:col-span-8" title="特征命中" description="各项目最近一次分析命中的线索数">
          <TraitHits :mid="snapshot?.categories ?? []" :pre="snapshot?.pre_categories ?? []" :top-rules="snapshot?.top_rules ?? []" />
        </Panel>
        <Panel fill class="xl:col-span-4" title="待办" description="只列不为 0 的项">
          <TodoList :todo="snapshot?.todo ?? []" />
        </Panel>
      </div>

      <!-- 四、最近完成的分析 -->
      <div class="rise" style="animation-delay: 180ms">
        <Panel flush title="最近完成的分析" description="同一项目同一阶段只列最新一次；点一行回到那个项目的分析">
          <div class="px-5 pb-4">
            <RecentRuns :recent="snapshot?.recent ?? []" />
          </div>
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
