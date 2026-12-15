<script setup lang="ts">
/**
 * 标中：投标文件围标串标。按定稿自上而下——
 * 结论卡 → 六段能力条 → 关联组与证据链（组索引 + 每组证据地图 + 证据链/智能体意见/下一步核实）
 * → 全部线索（按问题类型归纳）→ 分析覆盖与分析过程。
 * 分析进行中时结论卡的位置换成进度；点线索打开证据与复核抽屉。
 */
import { Target, Link2, Bot, ScanSearch } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import GradePill from '@/components/common/GradePill.vue'

import AllCluesTable from '@/components/analysis/AllCluesTable.vue'
import AnalysisBottom from '@/components/analysis/AnalysisBottom.vue'
import CapabilityLine from '@/components/analysis/CapabilityLine.vue'
import CaseConclusion from '@/components/analysis/CaseConclusion.vue'
import EvidenceMap from '@/components/analysis/EvidenceMap.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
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
  /** 六段链路（来自本次运行的追溯接口）；没取到时为空 */
  links?: TraceLink[] | null
  /** 本次运行的步骤与明细；读取中为 null */
  traceSteps?: TraceStep[] | null
  /** 从全链路/总览带着线索编号或投标人筛选进入 */
  focusClueId?: string | null
  filterBidder?: string | null
}>()
const emit = defineEmits<{ ask: []; trace: []; retry: []; clearFilter: [] }>()

/* ---------------------------------- 关联组与线索 ---------------------------------- */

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
const shortPair = (group: RelationGroup): string =>
  group.bidder_ids.map((id) => shortOf.value[id] ?? id).join(' × ')

/** 项目级智能研判里按参与主体匹配这一组的归纳、意见与下一步 */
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
  const text = matched?.assessment || group.conclusion
  return text.split('；')[0]!.replace(/^支持：/, '')
}

/* ---------------------------------- 抽屉联动 ---------------------------------- */
const drawerOpen = ref(false)
const drawerGroupId = ref<string | null>(null)
const drawerFocusClueId = ref<string | null>(null)

function openGroup(groupId: string, clueId: string | null = null) {
  drawerGroupId.value = groupId
  drawerFocusClueId.value = clueId
  drawerOpen.value = true
}

function openClue(clueId: string) {
  const group = props.result?.groups.find((item) => item.clues.some((clue) => clue.id === clueId))
  if (!group) return
  openGroup(group.id, clueId)
}

const activeGroupId = ref<string | null>(null)
const activeGroup = computed(() => sortedGroups.value.find((group) => group.id === activeGroupId.value) ?? sortedGroups.value[0] ?? null)
watch(
  sortedGroups,
  (groups) => {
    if (!groups.length) return
    if (!activeGroupId.value || !groups.some((group) => group.id === activeGroupId.value)) activeGroupId.value = groups[0]!.id
  },
  { immediate: true },
)
function pickGroup(groupId: string) {
  activeGroupId.value = groupId
  document.querySelector(`[data-group-main="${groupId}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

/* ---------------------------------- 投标人筛选 ---------------------------------- */
const filteredClues = computed(() => {
  const query = props.filterBidder?.trim()
  if (!query) return allGoods.value
  return allGoods.value.filter(
    (clue) =>
      clue.title.includes(query) ||
      clue.evidence.some((item) => (item.bidder_name ?? '').includes(query) || (item.file_name ?? '').includes(query)),
  )
})

/* ---------------------------------- 基础信息 ---------------------------------- */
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
  <div class="flex flex-col gap-0" data-mid-stage>
    <!-- 分析进行中 -->
    <section v-if="running" class="panel p-5">
      <div class="mb-3 flex items-center justify-between">
        <h2 class="text-[15px] font-semibold">分析进行中 · 第 {{ running.step }} 步 / 共 {{ running.step_count }} 步 · {{ running.step_name }}</h2>
        <span class="num text-xs text-muted-foreground">已用 {{ Math.floor(elapsed / 60) }} 分 {{ String(elapsed % 60).padStart(2, '0') }} 秒</span>
      </div>
      <ProgressSteps :steps="running.steps" :elapsed="elapsed" />
    </section>

    <ErrorNotice v-else-if="error && !result" :error="error" @retry="emit('retry')" />

    <div v-else-if="loading && !result" class="flex flex-col gap-4" aria-hidden="true">
      <div class="panel p-5"><Skeleton class="h-44 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-16 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-80 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-72 w-full" /></div>
    </div>

    <section v-else-if="!result" class="panel">
      <EmptyState
        :icon="ScanSearch"
        title="还没有分析过"
        description="上传齐招标文件、各家投标文件与平台导出表后开始分析，这里会给出结论、八项特征的命中情况与逐条线索。"
      />
    </section>

    <template v-else>
      <!-- 一、项目结论 -->
      <CaseConclusion
        :grade="result.grade"
        caption="项目风险等级"
        :headline="conclusion"
        :basis="result.rating_reason ?? ''"
        :stats="stats"
        :synthesis="result.synthesis"
        :scope="result.scope"
      />

      <!-- 二、本次分析六段链路 -->
      <CapabilityLine v-if="links && links.length" :links="links" />
      <p v-if="result.synthesis && !result.synthesis.available && result.synthesis.reason" class="capability-note">{{ result.synthesis.reason }}</p>

      <!-- 三、关联组与证据链 -->
      <section class="panel association">
        <header class="panel-h">
          <h2>关联组与证据链</h2>
          <span class="note">先看谁和谁有关联，再看依据和下一步</span>
          <span class="more">共 {{ sortedGroups.length }} 组</span>
        </header>
        <div v-if="!sortedGroups.length" class="px-5 py-8 text-[13px] text-muted-foreground">
          {{ result.conclusion || '没有发现关联组。' }}
        </div>
        <div v-else class="association-body">
          <aside class="group-list">
            <h3>关联组</h3>
            <button
              v-for="group in sortedGroups"
              :key="group.id"
              type="button"
              class="group-item"
              :class="activeGroup?.id === group.id ? 'on' : ''"
              @click="pickGroup(group.id)"
            >
              <span class="gt">{{ shortPair(group) }}</span>
              <span class="gm">
                <GradePill :grade="group.grade" />
                <span class="num">{{ group.clue_count }} 条线索</span>
              </span>
              <p>{{ groupGist(group) }}</p>
            </button>
          </aside>

          <section
            v-for="group in sortedGroups"
            :id="`group-${sortedGroups.indexOf(group) + 1}`"
            :key="group.id"
            class="group-main"
            :data-group-main="group.id"
          >
            <div class="group-title">
              <h3>{{ shortPair(group) }}</h3>
              <span class="gcount num">{{ group.clue_count }} 条线索 · {{ new Set(group.clues.map((c) => categoryLabel(c.category))).size }} 类问题</span>
            </div>
            <EvidenceMap :group="group" @clue="openClue" />
            <div class="group-insight">
              <div class="insight">
                <h4><Link2 :size="14" :stroke-width="1.75" aria-hidden="true" />证据链</h4>
                <p>{{ chainOf(group) }}</p>
              </div>
              <div class="insight agent">
                <h4><Bot :size="14" :stroke-width="1.75" aria-hidden="true" />智能体意见</h4>
                <p>{{ assessmentOf(group) }}</p>
              </div>
              <div class="insight">
                <h4><Target :size="14" :stroke-width="1.75" aria-hidden="true" />下一步核实</h4>
                <p>{{ nextOf(group) }}</p>
              </div>
            </div>
          </section>
        </div>
      </section>

      <!-- 四、全部线索 -->
      <section class="panel clues-panel">
        <header class="panel-h">
          <h2>全部线索</h2>
          <span class="note">
            {{ filteredClues.length }} 条，按问题类型归纳 · 规则等级与模型意见分别呈现
            <template v-if="filterBidder"> · 已按“{{ filterBidder }}”筛选</template>
          </span>
          <span class="more">
            <button v-if="filterBidder" type="button" class="more-btn" @click="emit('clearFilter')">清除筛选</button>
            <RouterLink :to="`/projects/${projectId}/report`">查看复核记录</RouterLink>
          </span>
        </header>
        <AllCluesTable v-if="filteredClues.length" :clues="filteredClues" @clue="openClue" />
        <p v-else class="px-5 py-8 text-[13px] text-muted-foreground">没有匹配的线索。</p>
      </section>

      <!-- 五、分析覆盖与分析过程 -->
      <AnalysisBottom
        :coverage="result.categories"
        :missing="result.missing"
        :steps="traceSteps ?? null"
        :excluded-count="result.excluded_count"
        :excluded-notes="result.excluded_notes"
      />

      <RelationGroupDrawer
        v-model:open="drawerOpen"
        :project-id="projectId"
        :group-id="drawerGroupId"
        :focus-clue-id="drawerFocusClueId"
        :can-review="canReview"
      />
    </template>
  </div>
</template>

<style scoped>
.association {
  margin-top: 22px;
}
.panel-h {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 55px;
  padding: 14px 20px;
  border-bottom: 1px solid #e6e9ee;
}
.panel-h h2 {
  color: #1a263b;
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
}
.panel-h .note {
  color: #657287;
  font-size: 13px;
}
.panel-h .more {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  color: var(--primary);
  font-size: 13px;
  white-space: nowrap;
}
.more-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--primary);
  font-size: 13px;
  cursor: pointer;
}
.association-body {
  display: grid;
  grid-template-columns: 248px minmax(0, 1fr);
  gap: 0 0;
}
.group-list {
  grid-column: 1;
  grid-row: 1 / span 8;
  border-right: 1px solid var(--border);
  background: #fafbfd;
}
.group-list h3 {
  padding: 13px 16px 10px;
  color: #667386;
  font-size: 12px;
  font-weight: 500;
}
.group-item {
  display: block;
  width: 100%;
  padding: 17px 18px;
  border: 0;
  border-top: 1px solid var(--border);
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.group-item.on {
  background: #e9eef7;
}
.group-item .gt {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #2d3b54;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.5;
}
.group-item .gm {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}
.group-item .gm > span:last-child {
  color: #667386;
  font-size: 12px;
}
.group-item p {
  display: -webkit-box;
  margin-top: 8px;
  overflow: hidden;
  color: #667386;
  font-size: 13px;
  line-height: 1.6;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.group-main {
  grid-column: 2;
  min-width: 0;
  margin-bottom: 18px;
  padding-bottom: 4px;
}
.group-main:last-child {
  margin-bottom: 0;
}
.group-title {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 22px;
}
.group-title h3 {
  font-size: 19px;
  font-weight: 600;
}
.group-title .gcount {
  color: #667386;
  font-size: 14px;
}
.group-insight {
  display: grid;
  grid-template-columns: 1.25fr 1.25fr 1fr;
  margin-top: 18px;
  border-top: 1px solid #e3e8ef;
}
.insight {
  padding: 17px 22px 19px;
  border-right: 1px solid #e5e9ef;
  background: #fff;
}
.insight:last-child {
  border-right: 0;
}
.insight.agent {
  background: #fdfaf3;
}
.insight h4 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
  color: #35435b;
  font-size: 14px;
  font-weight: 600;
}
.insight.agent h4 {
  color: var(--gold);
}
.insight p {
  color: #52617a;
  font-size: 13px;
  line-height: 1.7;
}
.clues-panel {
  margin-top: 22px;
}
.capability-note {
  margin-top: 8px;
  color: #667386;
  font-size: 13px;
}
@media (max-width: 1100px) {
  .association-body {
    grid-template-columns: 1fr;
  }
  .group-list {
    grid-row: auto;
    border-right: 0;
    border-bottom: 1px solid var(--border);
  }
  .group-main {
    grid-column: 1;
  }
  .group-insight {
    grid-template-columns: 1fr 1fr;
  }
  .insight:last-child {
    border-top: 1px solid #e5e9ef;
    border-right: 0;
  }
}
</style>
