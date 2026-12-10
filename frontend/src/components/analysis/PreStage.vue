<script setup lang="ts">
/**
 * 标前：采购文件排他性。自上而下四段——
 *   结论卡（结论等级、一句话结论、定级依据）→ 七项特征命中 → 问题条款清单 → 智能研判。
 * 招标文件是标前的唯一对象：查资格条件、采购需求、技术参数与评审规则里有没有隐性排他的条款。
 */
import { FileSearch } from '@lucide/vue'
import { computed, ref, watch } from 'vue'

import ConclusionCard from '@/components/analysis/ConclusionCard.vue'
import IssueDrawer from '@/components/analysis/IssueDrawer.vue'
import IssueTable from '@/components/analysis/IssueTable.vue'
import ReasoningPanel from '@/components/analysis/ReasoningPanel.vue'
import TraitMatrix, { type TraitRow } from '@/components/analysis/TraitMatrix.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useReviewTenderIssue } from '@/composables/useData'
import { runsApi } from '@/lib/api/inspection'
import { traitsOf } from '@/lib/traits'
import type { ReviewVerdict, TenderCheckResult } from '@/lib/types/analysis'

const props = defineProps<{
  projectId: string
  check: TenderCheckResult | null
  loading: boolean
  error: unknown
  canReview: boolean
  /** 这一次是不是选中的历史运行 */
  historical: boolean
  /** 招标文件分析正在启动 */
  starting?: boolean
  /** 从别处（全链路）带着一条线索回来：打开这一条的详情 */
  focusIssueId?: string | null
}>()
const emit = defineEmits<{ ask: []; trace: []; run: []; retry: [] }>()

const issues = computed(() => props.check?.issues ?? [])
const clues = computed(() => issues.value.map((issue) => issue.clue).filter((clue): clue is NonNullable<typeof clue> => Boolean(clue)))

const stats = computed(() => [
  { label: '已查条款', value: props.check?.requirement_count ?? 0 },
  { label: '问题条款', value: issues.value.length },
  { label: '重点关注', value: issues.value.filter((issue) => issue.grade === '重点关注').length },
  { label: '待复核', value: clues.value.filter((clue) => clue.review.verdict === 'pending').length },
])

/* ---------------------------------- 七项特征 ---------------------------------- */

const traitRows = computed<TraitRow[]>(() =>
  traitsOf('pre').map((trait) => ({
    trait,
    items: issues.value
      .filter((issue) => (trait.categories as readonly string[]).includes(issue.category))
      .map((issue) => ({ id: issue.id, title: issue.title, grade: issue.grade, parties: [issue.title], statutory: false })),
    missing: null,
  })),
)

const traitFilter = ref<string | null>(null)
const selectedTrait = computed(() => traitsOf('pre').find((trait) => trait.key === traitFilter.value) ?? null)
const filteredIssues = computed(() => {
  const trait = selectedTrait.value
  return trait ? issues.value.filter((issue) => (trait.categories as readonly string[]).includes(issue.category)) : issues.value
})

/* ---------------------------------- 详情与复核 ---------------------------------- */

const drawerOpen = ref(false)
const focusId = ref<string | null>(null)
const focusIssue = computed(() => issues.value.find((issue) => issue.id === focusId.value) ?? null)

function openIssue(issueId: string) {
  focusId.value = issueId
  drawerOpen.value = true
}

// 全链路里点了线索回到这里：线索清单取到之后打开那一条
watch(
  [() => props.focusIssueId, issues],
  ([id]) => {
    if (id && issues.value.some((issue) => issue.id === id)) openIssue(id)
  },
  { immediate: true },
)

const { mutate: review, isPending: reviewing } = useReviewTenderIssue(() => props.projectId)

/** 导出这一次招标文件分析的报告 */
function exportReport() {
  const runId = props.check?.run_id
  if (!runId) return
  const anchor = document.createElement('a')
  anchor.href = runsApi.reportUrl(runId, 'docx')
  anchor.rel = 'noopener'
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
}
</script>

<template>
  <div class="flex flex-col gap-4" data-pre-stage>
    <ErrorNotice v-if="error" :error="error" @retry="emit('retry')" />

    <div v-else-if="loading" class="flex flex-col gap-4" aria-hidden="true">
      <div class="panel p-5"><Skeleton class="h-40 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-44 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-72 w-full" /></div>
    </div>

    <!-- 还没有分析过招标文件 -->
    <Panel v-else-if="!check || check.status === 'never'">
      <EmptyState
        :icon="FileSearch"
        title="还没有分析过招标文件"
        description="分析会提取招标文件里的资格条件、采购需求、技术参数与评审规则，按七项特征逐条比对，给出问题条款、原文位置、修改建议与法规依据。"
      >
        <Button :disabled="starting" @click="emit('run')">{{ starting ? '正在启动…' : '开始分析' }}</Button>
      </EmptyState>
    </Panel>

    <!-- 分析进行中 -->
    <Panel v-else-if="check.status === 'running'" title="分析进行中" description="正在提取招标文件的条款并逐条比对；完成后自动显示结论">
      <div class="flex flex-col gap-3" role="status" aria-live="polite">
        <Skeleton class="h-32 w-full" />
        <Skeleton class="h-40 w-full" />
      </div>
    </Panel>

    <template v-else>
      <!-- 一、结论 -->
      <ConclusionCard
        :grade="check.grade ?? null"
        caption="分析结论"
        :headline="check.conclusion ?? ''"
        :basis="check.rating_reason ?? ''"
        :stats="stats"
        :synthesis="check.synthesis"
        export-label="导出报告"
        @export="exportReport"
        @ask="emit('ask')"
        @trace="emit('trace')"
      />

      <!-- 二、七项特征命中 -->
      <Panel title="特征命中" :description="historical ? '选中的这一次分析' : '点一项只看这一项的问题条款，再点一次看全部'">
        <TraitMatrix stage="pre" :rows="traitRows" :selected="traitFilter" @select="(key) => (traitFilter = key)" @fix="() => undefined" />
      </Panel>

      <!-- 三、问题条款清单 -->
      <Panel :title="selectedTrait ? `${selectedTrait.name}的问题条款` : '问题条款清单'" :description="`${filteredIssues.length} 条，按等级从重到轻；点一条看原文、修改建议与依据`">
        <IssueTable :issues="filteredIssues" @open="openIssue" />
      </Panel>

      <!-- 四、智能研判 -->
      <ReasoningPanel :project-id="projectId" stage="pre" :synthesis="check.synthesis" :clues="clues" @clue="openIssue" @trace="emit('trace')" @ask="emit('ask')" />
    </template>

    <IssueDrawer
      v-model:open="drawerOpen"
      :issue="focusIssue"
      :project-id="projectId"
      :can-review="canReview && Boolean(focusIssue?.clue)"
      :review-pending="reviewing"
      @review="(verdict: ReviewVerdict, note: string) => focusIssue && review({ issueId: focusIssue.id, verdict, note })"
    />
  </div>
</template>
