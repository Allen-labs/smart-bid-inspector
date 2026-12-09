<script setup lang="ts">
/**
 * 总览：整体风险怎样，哪里最需要关注。
 * 四段自上而下：指标带、分析台（示波屏上的关联图谱）、项目风险卡、九类特征分布与最近报告。
 * 进入时逐段淡入上移；有分析在进行时数据每两秒自动刷新。
 */
import { ChevronRight, FileText, FolderKanban, Plus } from '@lucide/vue'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import Panel from '@/components/common/Panel.vue'
import AnalysisConsole from '@/components/overview/AnalysisConsole.vue'
import MetricBand from '@/components/overview/MetricBand.vue'
import RiskCardGrid from '@/components/overview/RiskCardGrid.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import CategoryBars from '@/components/viz/CategoryBars.vue'
import type { CategoryRow } from '@/components/viz/CategoryBars.vue'
import { useOverview } from '@/composables/useData'
import AppShell from '@/layouts/AppShell.vue'
import { formatTime } from '@/lib/format'
import { CATEGORIES } from '@/lib/grades'

const router = useRouter()
const { data, isPending, error, refetch } = useOverview()

const projects = computed(() => data.value?.projects ?? [])
/** 数据时间：总览每次刷新都会带回来 */
const generatedAt = computed(() => data.value?.generated_at ?? '')
const running = computed(() => data.value?.running ?? [])
const todo = computed(() => data.value?.todo ?? [])
const metrics = computed(() => data.value?.metrics ?? [])
const reports = computed(() => data.value?.reports ?? [])

const isEmpty = computed(() => !isPending.value && !error.value && projects.value.length === 0)

/** 九类都列出，没命中的显示 0 */
const categoryRows = computed<CategoryRow[]>(() => {
  const hits = new Map((data.value?.categories ?? []).map((item) => [item.key, item.hits]))
  // 三个类别的数据这一期还没有接入（企业股东、历史项目），如实标成未分析，不当成 0 命中
  const unanalysed = new Set(['B6', 'B7', 'B8'])
  return CATEGORIES.map(({ key, name }) => ({ key, label: name, hits: hits.get(key) ?? 0, unanalysed: unanalysed.has(key), hint: unanalysed.has(key) ? '缺企业股东数据与历史项目记录' : null }))
})
</script>

<template>
  <AppShell>
    <!-- 右上角的主操作 -->
    <div class="rise mb-4 flex justify-end">
      <Button size="lg" @click="router.push('/projects/new')">
        <Plus :size="16" :stroke-width="1.75" />
        新建分析
      </Button>
    </div>

    <ErrorNotice v-if="error" :error="error" @retry="refetch()" />

    <!-- 加载：面板形状的骨架 -->
    <div v-else-if="isPending" class="flex flex-col gap-4" aria-hidden="true">
      <section class="panel">
        <div class="grid grid-cols-2 lg:grid-cols-4">
          <div v-for="index in 4" :key="index" class="flex flex-col gap-2.5 px-6 py-5">
            <Skeleton class="h-3 w-14" />
            <Skeleton class="h-10 w-20" />
            <Skeleton class="h-3 w-44 max-w-full" />
          </div>
        </div>
      </section>
      <section class="panel p-5">
        <div class="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <Skeleton class="h-[440px] rounded-screen lg:col-span-8" />
          <div class="flex flex-col gap-4 lg:col-span-4">
            <Skeleton class="h-28" />
            <Skeleton class="h-24" />
            <Skeleton class="min-h-24 flex-1" />
          </div>
        </div>
      </section>
      <section class="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        <div v-for="index in 6" :key="index" class="panel p-5">
          <div class="flex items-center gap-4">
            <Skeleton class="size-[72px] shrink-0 rounded-full" />
            <div class="min-w-0 flex-1 space-y-2">
              <Skeleton class="h-5 w-24 rounded-full" />
              <Skeleton class="h-4 w-full max-w-[180px]" />
              <Skeleton class="h-3 w-32" />
            </div>
          </div>
          <Skeleton class="mt-4 h-4 w-full" />
          <Skeleton class="mt-3 h-3 w-2/3" />
        </div>
      </section>
      <section class="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div v-for="index in 2" :key="index" class="panel p-5">
          <Skeleton v-for="row in 4" :key="row" class="mt-2.5 h-6 w-full first:mt-0" />
        </div>
      </section>
    </div>

    <!-- 空：一个项目都没有 -->
    <EmptyState
      v-else-if="isEmpty"
      :icon="FolderKanban"
      title="还没有项目"
      description="新建一个项目，上传招标与投标文件并开始分析，这里会给出围标串标风险的全貌。"
    >
      <Button size="lg" @click="router.push('/projects/new')">
        <Plus :size="16" :stroke-width="1.75" />
        新建分析
      </Button>
    </EmptyState>

    <div v-else class="flex flex-col gap-4">
      <!-- 页头：这一屏的标题与数据时间 -->
      <header class="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 class="text-[26px] leading-tight font-semibold tracking-tight text-foreground">总览</h1>
          <p class="mt-1 text-[13px] text-muted-foreground">围标串标风险的全貌，每个数字都能点开下钻</p>
        </div>
        <p class="text-[12.5px] text-foreground-3">数据截至 <span class="num">{{ formatTime(generatedAt) }}</span></p>
      </header>

      <!-- 一、指标带 -->
      <div class="rise">
        <MetricBand :metrics="metrics" />
      </div>

      <!-- 二、分析台 -->
      <div class="rise" style="animation-delay: 60ms">
        <AnalysisConsole :projects="projects" :running="running" :todo="todo" />
      </div>

      <!-- 三、项目风险卡 -->
      <div class="rise" style="animation-delay: 120ms">
        <RiskCardGrid :projects="projects" />
      </div>

      <!-- 四、九类分布与最近报告 -->
      <div class="rise grid grid-cols-1 gap-4 lg:grid-cols-2" style="animation-delay: 180ms">
        <Panel title="九类特征命中分布">
          <CategoryBars :rows="categoryRows" @select="router.push('/rules')" />
        </Panel>

        <Panel title="最近报告">
          <div v-if="reports.length" class="flex flex-col -my-1">
            <button
              v-for="report in reports"
              :key="report.project_id"
              type="button"
              class="-mx-2 flex items-center gap-3 rounded-sm px-2 py-2.5 text-left transition-colors duration-150 hover:bg-muted"
              @click="router.push(`/projects/${report.project_id}/report`)"
            >
              <span class="min-w-0 flex-1">
                <span class="block truncate text-sm font-medium text-foreground">{{ report.project_name }}</span>
                <span class="mt-0.5 block text-xs text-muted-foreground">
                  经办人 {{ report.operator }} · {{ formatTime(report.generated_at) }} 出报告
                </span>
              </span>
              <GradeBadge :grade="report.grade" />
              <ChevronRight :size="16" :stroke-width="1.75" class="shrink-0 text-line-strong" aria-hidden="true" />
            </button>
          </div>
          <EmptyState
            v-else
            :icon="FileText"
            title="还没有风险分析报告"
            description="完成分析并复核关联组后出报告，出过的在这里翻看。"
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
