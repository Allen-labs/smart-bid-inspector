<script setup lang="ts">
/**
 * 标中：项目结论 → 单关联组证据 → 渐进披露的全部线索、覆盖与过程。
 * 最新结果复用关联组复核抽屉；历史结果使用同一快照的只读抽屉，避免混入最新数据。
 */
import { Target, Link2, Bot, ScanSearch } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import AllCluesTable from '@/components/analysis/AllCluesTable.vue'
import AnalysisBottom from '@/components/analysis/AnalysisBottom.vue'
import CapabilityLine from '@/components/analysis/CapabilityLine.vue'
import CaseConclusion from '@/components/analysis/CaseConclusion.vue'
import EvidenceMap from '@/components/analysis/EvidenceMap.vue'
import HistoricalGroupDrawer from '@/components/analysis/HistoricalGroupDrawer.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradePill from '@/components/common/GradePill.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import ProgressSteps from '@/components/viz/ProgressSteps.vue'
import RelationGroupDrawer from '@/views/project/RelationGroupDrawer.vue'
import { categoryLabel } from '@/lib/grades'
import { shortNames } from '@/lib/names'
import type { AnalysisResult, RelationGroup, RiskGrade, RunningAnalysis } from '@/lib/types/analysis'
import type { TraceLink, TraceStep } from '@/lib/types/trace'

const props = defineProps<{
  projectId: string
  result: AnalysisResult | null
  loading?: boolean
  error?: unknown
  running: RunningAnalysis | null
  elapsed: number
  canReview: boolean
  historical: boolean
  links?: TraceLink[] | null
  traceSteps?: TraceStep[] | null
  traceLoading?: boolean
  traceError?: unknown
  focusClueId?: string | null
  filterBidder?: string | null
}>()
const emit = defineEmits<{ ask: []; trace: []; retry: []; retryTrace: []; clearFilter: [] }>()

const GRADE_ORDER: readonly string[] = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
const gradeIndexOf = (grade: RiskGrade): number => {
  const index = GRADE_ORDER.indexOf(grade)
  return index === -1 ? GRADE_ORDER.length : index
}

const sortedGroups = computed(() =>
  (props.result?.groups ?? [])
    .filter((group) => group.review.verdict !== 'excluded')
    .sort((a, b) => gradeIndexOf(a.grade) - gradeIndexOf(b.grade) || b.clue_count - a.clue_count),
)
const allGoods = computed(() => sortedGroups.value.flatMap((group) => group.clues))
const pendingCount = computed(() => allGoods.value.filter((clue) => clue.review.verdict === 'pending').length)
const bidderCount = computed(() => new Set(allGoods.value.flatMap((clue) => clue.evidence.map((item) => item.bidder_id)).filter(Boolean)).size)

const shortOf = computed(() => {
  const nodes = new Map<string, { id: string; label: string }>()
  for (const clue of allGoods.value) {
    for (const item of clue.evidence) {
      if (item.bidder_id && item.bidder_name && !nodes.has(item.bidder_id)) nodes.set(item.bidder_id, { id: item.bidder_id, label: item.bidder_name })
    }
  }
  return shortNames([...nodes.values()])
})
const shortPair = (group: RelationGroup): string => group.bidder_ids.map((id) => shortOf.value[id] ?? id).join(' × ')

const synthesisGroupOf = (group: RelationGroup) => {
  const groups = props.result?.synthesis?.groups ?? []
  const names = new Set(group.bidder_names)
  return (
    groups.find((item) => item.parties.length === names.size && item.parties.every((party) => names.has(party))) ??
    groups.find((item) => item.parties.some((party) => names.has(party)) && item.parties.length === names.size) ??
    null
  )
}
function chainOf(group: RelationGroup): string {
  const matched = synthesisGroupOf(group)
  if (matched?.chain) return matched.chain.replace(/\[\d+\]/g, '').replace(/\s+([，。；])/g, '$1').trim()
  return group.hardest.text
}
function assessmentOf(group: RelationGroup): string {
  const matched = synthesisGroupOf(group)
  if (matched?.assessment) return matched.assessment
  const first = group.clues.find((clue) => clue.model_reason)
  return first?.model_reason ? `${first.model_opinion ?? ''}：${first.model_reason}`.replace(/^：/, '') : '本次没有模型意见，按规则结论呈现'
}
function nextOf(group: RelationGroup): string {
  const matched = synthesisGroupOf(group)
  if (matched?.next) return matched.next
  const first = group.clues.find((clue) => clue.suggestion)
  return first?.suggestion ?? '结合原件逐条核实。'
}
const groupGist = (group: RelationGroup): string => {
  const matched = synthesisGroupOf(group)
  return (matched?.assessment || group.conclusion).split('；')[0]!.replace(/^支持：/, '')
}

/* 单关联组与抽屉 */
const activeGroupId = ref<string | null>(null)
const activeGroup = computed(() => sortedGroups.value.find((group) => group.id === activeGroupId.value) ?? sortedGroups.value[0] ?? null)
watch(
  sortedGroups,
  (groups) => {
    if (!groups.length) {
      activeGroupId.value = null
      return
    }
    if (!activeGroupId.value || !groups.some((group) => group.id === activeGroupId.value)) activeGroupId.value = groups[0]!.id
  },
  { immediate: true },
)
function pickGroup(groupId: string) {
  activeGroupId.value = groupId
}

const drawerOpen = ref(false)
const drawerGroupId = ref<string | null>(null)
const drawerFocusClueId = ref<string | null>(null)
const drawerGroup = computed(() => props.result?.groups.find((group) => group.id === drawerGroupId.value) ?? null)

function openGroup(groupId: string, clueId: string | null = null) {
  drawerGroupId.value = groupId
  drawerFocusClueId.value = clueId
  drawerOpen.value = true
}
function openClue(clueId: string) {
  const group = props.result?.groups.find((item) => item.clues.some((clue) => clue.id === clueId))
  if (group) openGroup(group.id, clueId)
}

const nextPendingClue = computed(() => allGoods.value.find((clue) => clue.review.verdict === 'pending') ?? null)
function openNextPending() {
  if (props.historical) return
  if (nextPendingClue.value) openClue(nextPendingClue.value.id)
}
const focusedVerdict = computed(() => allGoods.value.find((clue) => clue.id === drawerFocusClueId.value)?.review.verdict ?? null)
watch(focusedVerdict, (now, before) => {
  if (!drawerOpen.value || props.historical || before !== 'pending' || now === 'pending') return
  if (nextPendingClue.value) openClue(nextPendingClue.value.id)
  else drawerOpen.value = false
})

const filteredClues = computed(() => {
  const query = props.filterBidder?.trim()
  if (!query) return allGoods.value
  return allGoods.value.filter(
    (clue) => clue.title.includes(query) || clue.evidence.some((item) => (item.bidder_name ?? '').includes(query) || (item.file_name ?? '').includes(query)),
  )
})

const conclusion = computed(() => {
  const current = props.result
  if (!current) return ''
  if (current.synthesis?.available) return current.synthesis.headline
  if (current.conclusion && !current.synthesis) return current.conclusion
  if (current.rating_reason) return current.rating_reason
  return current.groups.length ? `发现 ${current.groups.length} 个关联组，命中 ${allGoods.value.length} 条线索。` : '已查范围内没有发现围标串标线索。'
})
const stats = computed(() => [
  { label: '投标人', value: bidderCount.value },
  { label: '线索', value: allGoods.value.length },
  { label: '关联组', value: sortedGroups.value.length },
  { label: '待复核', value: pendingCount.value },
])
</script>

<template>
  <div class="flex min-w-0 flex-col" data-mid-stage>
    <section v-if="running" class="panel p-5">
      <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-[15px] font-semibold">分析进行中 · 第 {{ running.step }} 步 / 共 {{ running.step_count }} 步 · {{ running.step_name }}</h2>
        <span class="num text-xs text-muted-foreground">已用 {{ Math.floor(elapsed / 60) }} 分 {{ String(elapsed % 60).padStart(2, '0') }} 秒</span>
      </div>
      <ProgressSteps :steps="running.steps" :elapsed="elapsed" />
    </section>

    <ErrorNotice v-else-if="error && !result" :error="error" @retry="emit('retry')" />

    <div v-else-if="loading && !result" class="flex flex-col gap-4" aria-hidden="true">
      <Skeleton class="h-44 w-full" />
      <Skeleton class="h-20 w-full" />
      <Skeleton class="h-80 w-full" />
    </div>

    <section v-else-if="!result" class="panel">
      <EmptyState
        :icon="ScanSearch"
        title="还没有分析过"
        description="上传齐招标文件、各家投标文件与平台导出表后开始分析，这里会给出结论、关联组与逐条线索。"
      />
    </section>

    <template v-else>
      <CaseConclusion
        :grade="result.grade"
        caption="项目风险等级"
        :headline="conclusion"
        :basis="result.rating_reason ?? ''"
        :stats="stats"
        :synthesis="result.synthesis"
        :scope="result.scope"
      />

      <section class="panel association">
        <header class="panel-h">
          <div class="min-w-0">
            <h2>关联组与证据链</h2>
            <p>从问题最重的组开始，一次核对一组</p>
          </div>
          <Button v-if="!historical && nextPendingClue" variant="outline" size="sm" class="shrink-0" @click="openNextPending">
            复核下一条<span class="num text-xs text-muted-foreground">{{ pendingCount }} 条待复核</span>
          </Button>
          <span v-else-if="!historical" class="text-xs text-grade-ok">线索已复核完</span>
          <span v-else class="text-xs font-medium text-grade-suspect">历史快照只读</span>
        </header>

        <div v-if="!sortedGroups.length" class="px-5 py-8 text-[13px] text-muted-foreground">
          {{ result.conclusion || '没有发现关联组。' }}
        </div>
        <div v-else class="association-body">
          <aside class="group-list" aria-label="关联组列表">
            <button
              v-for="group in sortedGroups"
              :key="group.id"
              type="button"
              class="group-item"
              :class="activeGroup?.id === group.id ? 'on' : ''"
              :aria-pressed="activeGroup?.id === group.id"
              @click="pickGroup(group.id)"
            >
              <span class="gt">{{ shortPair(group) }}</span>
              <span class="gm"><GradePill :grade="group.grade" /><span class="num">{{ group.clue_count }} 条线索</span></span>
              <p>{{ groupGist(group) }}</p>
            </button>
          </aside>

          <section v-if="activeGroup" :id="`group-${sortedGroups.indexOf(activeGroup) + 1}`" class="group-main" :data-group-main="activeGroup.id">
            <div class="group-title">
              <div class="min-w-0">
                <h3>{{ shortPair(activeGroup) }}</h3>
                <p class="gcount num">{{ activeGroup.clue_count }} 条线索 · {{ new Set(activeGroup.clues.map((c) => categoryLabel(c.category))).size }} 类问题</p>
              </div>
              <Button variant="outline" size="xs" class="shrink-0" @click="openGroup(activeGroup.id)">证据与组复核</Button>
            </div>
            <EvidenceMap :group="activeGroup" @clue="openClue" />
            <div class="group-insight">
              <div class="insight">
                <h4><Link2 :size="14" :stroke-width="1.75" aria-hidden="true" />证据链</h4>
                <p>{{ chainOf(activeGroup) }}</p>
              </div>
              <div class="insight agent">
                <h4><Bot :size="14" :stroke-width="1.75" aria-hidden="true" />智能体意见</h4>
                <p>{{ assessmentOf(activeGroup) }}</p>
              </div>
              <div class="insight">
                <h4><Target :size="14" :stroke-width="1.75" aria-hidden="true" />下一步核实</h4>
                <p>{{ nextOf(activeGroup) }}</p>
              </div>
            </div>
          </section>
        </div>
      </section>

      <details class="panel disclosure clues-panel" :open="Boolean(filterBidder)">
        <summary>
          <span class="summary-title">全部线索</span>
          <span class="summary-note">{{ filteredClues.length }} 条，按问题大类归纳<template v-if="filterBidder"> · 已按“{{ filterBidder }}”筛选</template></span>
          <span class="summary-action">展开 / 收起</span>
        </summary>
        <div class="disclosure-body">
          <div v-if="filterBidder" class="filter-line">
            <span>只显示与“{{ filterBidder }}”相关的线索</span>
            <button type="button" @click="emit('clearFilter')">清除筛选</button>
          </div>
          <AllCluesTable v-if="filteredClues.length" :clues="filteredClues" @clue="openClue" />
          <EmptyState v-else :icon="ScanSearch" title="没有匹配的线索" description="清除投标人筛选后可查看本次运行的全部线索。" />
          <div class="clues-foot"><RouterLink :to="`/projects/${projectId}/report`">查看复核记录</RouterLink></div>
        </div>
      </details>

      <details class="analysis-more">
        <summary>
          <span class="summary-title">分析覆盖与过程</span>
          <span class="summary-note">六段链路、已核与缺资料项、实际步骤和耗时</span>
          <span class="summary-action">展开 / 收起</span>
        </summary>
        <div class="analysis-more-body">
          <CapabilityLine v-if="links && links.length" :links="links" />
          <p v-if="result.synthesis && !result.synthesis.available && result.synthesis.reason" class="capability-note">{{ result.synthesis.reason }}</p>
          <AnalysisBottom
            :coverage="result.categories"
            :missing="result.missing"
            :steps="traceSteps ?? null"
            :steps-loading="traceLoading"
            :steps-error="traceError"
            :excluded-count="result.excluded_count"
            :excluded-notes="result.excluded_notes"
            @retry="emit('retryTrace')"
          />
        </div>
      </details>

      <RelationGroupDrawer
        v-if="!historical"
        v-model:open="drawerOpen"
        :project-id="projectId"
        :group-id="drawerGroupId"
        :focus-clue-id="drawerFocusClueId"
        :can-review="canReview"
      />
      <HistoricalGroupDrawer v-else v-model:open="drawerOpen" :group="drawerGroup" :focus-clue-id="drawerFocusClueId" />
    </template>
  </div>
</template>

<style scoped>
.association,
.clues-panel,
.analysis-more {
  margin-top: 16px;
}
.panel-h {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  min-height: 52px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--border);
}
.panel-h h2,
.summary-title {
  color: var(--foreground);
  font-size: 15px;
  font-weight: 600;
}
.panel-h p {
  margin-top: 2px;
  color: var(--muted-foreground);
  font-size: 12px;
}
.association-body {
  display: grid;
  grid-template-columns: 232px minmax(0, 1fr);
}
.group-list {
  min-width: 0;
  border-right: 1px solid var(--border);
  background: var(--muted);
}
.group-item {
  display: block;
  width: 100%;
  padding: 14px 16px;
  border: 0;
  border-bottom: 1px solid var(--border);
  background: transparent;
  text-align: left;
}
.group-item.on {
  background: var(--primary-soft);
}
.group-item .gt {
  display: block;
  color: var(--foreground);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.5;
}
.group-item .gm {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 7px;
}
.group-item .gm > span:last-child,
.group-item p,
.gcount {
  color: var(--muted-foreground);
  font-size: 12px;
}
.group-item p {
  display: -webkit-box;
  margin-top: 7px;
  overflow: hidden;
  line-height: 1.6;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.group-main {
  min-width: 0;
}
.group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
}
.group-title h3 {
  overflow-wrap: anywhere;
  font-size: 17px;
  font-weight: 600;
}
.group-title .gcount {
  margin-top: 3px;
}
.group-insight {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-top: 14px;
  border-top: 1px solid var(--border);
}
.insight {
  min-width: 0;
  padding: 14px 18px 16px;
  border-right: 1px solid var(--border);
}
.insight:last-child {
  border-right: 0;
}
.insight.agent {
  background: var(--primary-soft);
}
.insight h4 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
  color: var(--foreground);
  font-size: 13px;
  font-weight: 600;
}
.insight.agent h4 {
  color: var(--primary);
}
.insight p {
  color: var(--muted-foreground);
  font-size: 13px;
  line-height: 1.7;
}
.disclosure > summary,
.analysis-more > summary {
  display: flex;
  min-height: 52px;
  cursor: pointer;
  list-style: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  padding: 12px 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-panel);
  background: var(--card);
  box-shadow: var(--shadow-card);
}
.disclosure > summary {
  border: 0;
  border-radius: 0;
  box-shadow: none;
}
.disclosure > summary::-webkit-details-marker,
.analysis-more > summary::-webkit-details-marker {
  display: none;
}
.summary-note {
  min-width: 0;
  flex: 1;
  color: var(--muted-foreground);
  font-size: 12px;
}
.summary-action {
  color: var(--primary);
  font-size: 12px;
  white-space: nowrap;
}
.disclosure-body {
  border-top: 1px solid var(--border);
}
.filter-line,
.clues-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 18px;
  color: var(--muted-foreground);
  font-size: 12px;
}
.filter-line {
  border-bottom: 1px solid var(--border);
}
.filter-line button,
.clues-foot a {
  color: var(--primary);
}
.clues-foot {
  justify-content: flex-end;
  border-top: 1px solid var(--border);
}
.analysis-more-body {
  padding-top: 12px;
}
.capability-note {
  margin: 8px 0 12px;
  color: var(--muted-foreground);
  font-size: 13px;
}
@media (max-width: 1100px) {
  .association-body {
    grid-template-columns: 1fr;
  }
  .group-list {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    border-right: 0;
    border-bottom: 1px solid var(--border);
  }
  .group-insight {
    grid-template-columns: 1fr;
  }
  .insight {
    border-right: 0;
    border-bottom: 1px solid var(--border);
  }
  .insight:last-child {
    border-bottom: 0;
  }
}
@media (max-width: 640px) {
  .group-list {
    grid-template-columns: 1fr;
  }
}
</style>
