<script setup lang="ts">
/**
 * 标中：投标文件围标串标。自上而下四段——
 *   结论卡（等级、一句话结论、定级依据）→ 八项特征命中 → 线索清单与关系图谱 → 智能研判 → 关联组 → 分析范围。
 * 先看结论，再按特征点看查出了什么，最后才进单条线索；分析进行中时结论卡的位置换成进度。
 */
import { Check, ChevronDown, ScanSearch } from '@lucide/vue'
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import ClueTable from '@/components/analysis/ClueTable.vue'
import ConclusionCard from '@/components/analysis/ConclusionCard.vue'
import GroupCard from '@/components/analysis/GroupCard.vue'
import ReasoningPanel from '@/components/analysis/ReasoningPanel.vue'
import TraitMatrix, { type TraitItem, type TraitRow } from '@/components/analysis/TraitMatrix.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import ProgressSteps from '@/components/viz/ProgressSteps.vue'
import RelationGraph from '@/components/viz/RelationGraph.vue'
import RelationGroupDrawer from '@/views/project/RelationGroupDrawer.vue'
import { shortNames } from '@/lib/names'
import { traitsOf } from '@/lib/traits'
import type { AnalysisResult, CategoryKey, RelationGraphEdge, RelationGraphNode, RiskGrade, RunningAnalysis } from '@/lib/types/analysis'

const props = defineProps<{
  projectId: string
  result: AnalysisResult | null
  loading?: boolean
  error?: unknown
  running: RunningAnalysis | null
  /** 已用秒数 */
  elapsed: number
  canReview: boolean
  /** 这一次是不是选中的历史运行 */
  historical: boolean
}>()
const emit = defineEmits<{ ask: []; trace: []; retry: [] }>()

/* ---------------------------------- 关联组与线索 ---------------------------------- */

const sortedGroups = computed(() =>
  (props.result?.groups ?? [])
    .filter((group) => group.review.verdict !== 'excluded')
    .sort((a, b) => gradeIndexOf(a.grade) - gradeIndexOf(b.grade) || b.clue_count - a.clue_count),
)
const excludedGroups = computed(() => (props.result?.groups ?? []).filter((group) => group.review.verdict === 'excluded'))
const allGroups = computed(() => [...sortedGroups.value, ...excludedGroups.value])
/** 全部线索：已排除的关联组里的也算，清单与研判引用要能对回去 */
const allClues = computed(() => allGroups.value.flatMap((group) => group.clues))
const pendingCount = computed(() => allClues.value.filter((clue) => clue.review.verdict === 'pending').length)
const bidderCount = computed(() => new Set(allClues.value.flatMap((clue) => clue.evidence.map((item) => item.bidder_id)).filter(Boolean)).size)

const GRADE_ORDER: readonly string[] = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
const gradeIndexOf = (grade: RiskGrade): number => {
  const index = GRADE_ORDER.indexOf(grade)
  return index === -1 ? GRADE_ORDER.length : index
}

/** 没有智能研判时顶上去的一句话：定级依据优先，其次按关联组与线索说 */
const conclusion = computed(() => {
  const current = props.result
  if (!current) return ''
  if (current.synthesis?.available) return current.synthesis.headline
  if (current.conclusion && !current.synthesis) return current.conclusion
  if (current.rating_reason) return current.rating_reason
  return current.groups.length ? `发现 ${current.groups.length} 个关联组，命中 ${allClues.value.length} 条线索。` : '已查范围内没有发现围标串标线索。'
})

const stats = computed(() => [
  { label: '投标人', value: bidderCount.value },
  { label: '线索', value: allClues.value.length },
  { label: '关联组', value: sortedGroups.value.length },
  { label: '待复核', value: pendingCount.value },
])

/* ---------------------------------- 八项特征 ---------------------------------- */

const shortOf = computed(() => {
  const nodes = new Map<string, string>()
  for (const clue of allClues.value) {
    for (const item of clue.evidence) {
      if (item.bidder_id && item.bidder_name && !nodes.has(item.bidder_id)) nodes.set(item.bidder_id, item.bidder_name)
    }
  }
  return shortNames([...nodes.entries()].map(([id, label]) => ({ id, label })))
})

const traitRows = computed<TraitRow[]>(() => {
  const coverage = new Map((props.result?.categories ?? []).map((item) => [item.key, item]))
  const clueOfTrait = (key: string): TraitItem[] =>
    allClues.value
      .filter((clue) => clue.category === key)
      .map((clue) => ({
        id: clue.id,
        title: clue.title,
        grade: clue.grade,
        parties: [...new Set(clue.evidence.map((item) => item.bidder_id).filter((id): id is string => Boolean(id)))].map((id) => shortOf.value[id] ?? id),
        statutory: clue.weight === 'statutory',
      }))
  return traitsOf('mid').map((trait) => {
    const items = trait.categories.flatMap((key) => clueOfTrait(key as CategoryKey))
    const gap = trait.categories
      .map((key) => ({ row: coverage.get(key as CategoryKey), count: clueOfTrait(key as CategoryKey).length }))
      .find((entry) => entry.row?.status === 'unanalysed' && !entry.count)?.row
    return { trait, items, missing: gap ? { label: gap.missing ?? '缺对照材料', how: gap.how ?? '' } : null }
  })
})

const traitFilter = ref<string | null>(null)
const selectedTrait = computed(() => traitsOf('mid').find((trait) => trait.key === traitFilter.value) ?? null)
const filteredClues = computed(() => {
  const trait = selectedTrait.value
  return trait ? allClues.value.filter((clue) => (trait.categories as readonly string[]).includes(clue.category)) : allClues.value
})

const unanalysed = computed(() => traitRows.value.filter((row) => row.missing && !row.items.length))
const missing = computed(() => props.result?.missing ?? [])

/* ---------------------------------- 抽屉与卡片联动 ---------------------------------- */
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

const highlightGroupId = ref<string | null>(null)
const cardEls = new Map<string, HTMLElement>()
/** GroupCard 是组件，函数引用拿到的是实例；取它的根元素用来滚动定位 */
const setCardEl = (id: string) => (el: unknown) => {
  const root = (el as { $el?: HTMLElement } | null)?.$el
  if (root) cardEls.set(id, root)
  else if (el instanceof HTMLElement) cardEls.set(id, el)
  else cardEls.delete(id)
}
let highlightTimer: ReturnType<typeof setTimeout> | undefined
function focusGroup(groupId: string) {
  highlightGroupId.value = groupId
  cardEls.get(groupId)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  if (highlightTimer) clearTimeout(highlightTimer)
  highlightTimer = setTimeout(() => {
    highlightGroupId.value = null
  }, 2400)
}

/* ---------------------------------- 关系图谱 ---------------------------------- */

const graph = computed(() => (props.running ? props.running.graph ?? props.result?.graph ?? null : props.result?.graph ?? null))
const reveal = computed(() => {
  const current = props.running
  if (current) return Math.min(1, current.step / Math.max(1, current.step_count))
  return 1
})
function groupOfClue(clueId?: string) {
  if (!clueId) return null
  return props.result?.groups.find((group) => group.clues.some((clue) => clue.id === clueId)) ?? null
}
function onNode(node: RelationGraphNode) {
  const bidderId = node.bidder_id ?? null
  const group = bidderId ? props.result?.groups.find((item) => item.bidder_ids.includes(bidderId)) ?? null : null
  const edge = props.result?.graph.edges.find((item) => item.source === node.id || item.target === node.id)
  const found = group ?? groupOfClue(edge?.clue_ids[0])
  if (found) focusGroup(found.id)
}
function onEdge(edge: RelationGraphEdge) {
  const group = groupOfClue(edge.clue_ids[0])
  if (group) openGroup(group.id, edge.clue_ids[0] ?? null)
}

/** 屏上状态行的时间：12-07 15:42 */
function shortTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

const judgedCount = computed(() => {
  const judgement = props.result?.judgement
  return judgement ? judgement.supported + judgement.overruled + judgement.doubtful : 0
})

/* ---------------------------------- 分析范围 ---------------------------------- */

const analysedCount = computed(() => (props.result?.categories ?? []).filter((item) => item.status === 'analysed').length)
const excludedOpen = ref(false)

/** 特征块上点“补数据”：滚到页尾的“分析范围”，那里写明缺什么、去哪补 */
function onTraitFix() {
  document.querySelector('[data-missing-panel]')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}
</script>

<template>
  <div class="flex flex-col gap-4" data-mid-stage>
    <!-- 分析进行中：结论卡的位置换成进度 -->
    <Panel v-if="running" title="分析进行中" :description="`第 ${running.step} 步 · 共 ${running.step_count} 步 · ${running.step_name}`">
      <template #actions>
        <span class="num text-xs text-muted-foreground">已用 {{ Math.floor(elapsed / 60) }} 分 {{ String(elapsed % 60).padStart(2, '0') }} 秒</span>
      </template>
      <ProgressSteps :steps="running.steps" :elapsed="elapsed" />
    </Panel>

    <!-- 结果读取失败 -->
    <ErrorNotice v-else-if="error && !result" :error="error" @retry="emit('retry')" />

    <!-- 结果读取中 -->
    <div v-else-if="loading && !result" class="flex flex-col gap-4" aria-hidden="true">
      <div class="panel p-5"><Skeleton class="h-40 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-44 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-72 w-full" /></div>
    </div>

    <!-- 还没有分析过 -->
    <Panel v-else-if="!result">
      <EmptyState
        :icon="ScanSearch"
        title="还没有分析过"
        description="上传齐招标文件、各家投标文件与平台导出表后开始分析，这里会给出结论、八项特征的命中情况与逐条线索。"
      />
    </Panel>

    <template v-if="result">
      <!-- 一、结论 -->
      <ConclusionCard
        :grade="result.grade"
        caption="项目风险等级"
        :headline="conclusion"
        :basis="result.rating_reason ?? ''"
        :stats="stats"
        :synthesis="result.synthesis"
        :scope="result.scope"
        :report-to="`/projects/${projectId}/report`"
        @ask="emit('ask')"
        @trace="emit('trace')"
      />

      <!-- 二、八项特征命中 -->
      <Panel title="特征命中" :description="historical ? '选中的这一次分析' : '点一项只看这一项的线索，再点一次看全部'">
        <TraitMatrix stage="mid" :rows="traitRows" :selected="traitFilter" @select="(key) => (traitFilter = key)" @fix="onTraitFix" />
      </Panel>

      <!-- 三、线索清单与关系图谱 -->
      <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
        <Panel class="min-w-0 xl:col-span-7" :title="selectedTrait ? `${selectedTrait.name}的线索` : '线索清单'" :description="`${filteredClues.length} 条，按等级从重到轻；点一条打开证据`">
          <ClueTable :clues="filteredClues" @open="openClue" />
        </Panel>
        <Panel class="min-w-0 xl:col-span-5" title="关系图谱" description="点连线看这一组的依据，点投标人高亮它所在的关联组" flush>
          <RelationGraph
            v-if="graph"
            :graph="graph"
            :top-inset="40"
            :height="430"
            :reveal="reveal"
            :active="Boolean(running)"
            enter
            @node="onNode"
            @edge="onEdge"
          >
            <template #status>
              <span v-if="running" class="inline-flex items-center gap-1.5 text-xs text-ink-text-dim">
                <span class="size-1.5 animate-pulse rounded-full bg-signal" aria-hidden="true" />
                分析中 · 第 <span class="num">{{ running.step }}</span> 步
              </span>
              <span v-else class="text-xs text-ink-text-dim">
                最近分析 <span class="num">{{ shortTime(result.finished_at) }}</span><template v-if="judgedCount"> · 模型判断了 <span class="num">{{ judgedCount }}</span> 条线索</template>
              </span>
            </template>
          </RelationGraph>
          <div v-else class="flex h-[430px] items-center justify-center text-sm text-muted-foreground">图谱在分析完成后画出</div>
        </Panel>
      </div>

      <!-- 四、智能研判 -->
      <ReasoningPanel :project-id="projectId" stage="mid" :synthesis="result.synthesis" :clues="allClues" @clue="openClue" @trace="emit('trace')" @ask="emit('ask')" />

      <!-- 五、关联组：哪几家可能是一组 -->
      <Panel title="关联组" :description="sortedGroups.length ? `按等级与证据从重到轻${excludedGroups.length ? `，${excludedGroups.length} 个已排除` : ''}` : '没有发现关联组'">
        <div v-if="!allGroups.length" class="flex items-start gap-3 py-1">
          <span class="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground">
            <Check :size="18" :stroke-width="1.75" aria-hidden="true" />
          </span>
          <div class="min-w-0">
            <p class="text-[15px] font-medium text-foreground">没有发现关联组</p>
            <p class="mt-1 text-sm leading-[1.7] text-muted-foreground">{{ result.conclusion }}</p>
          </div>
        </div>
        <div v-else class="grid grid-cols-1 gap-3 xl:grid-cols-2">
          <GroupCard
            v-for="group in allGroups"
            :key="group.id"
            :ref="setCardEl(group.id)"
            :group="group"
            :highlighted="highlightGroupId === group.id"
            @open="openGroup(group.id)"
          />
        </div>
      </Panel>

      <!-- 六、分析范围：查了哪几项、哪几项没查到、排除了什么 -->
      <Panel title="分析范围" :description="`八项特征里分析了 ${analysedCount} 项${unanalysed.length ? `，${unanalysed.length} 项因缺数据未分析` : ''}`">
        <ul v-if="missing.length" class="flex flex-col gap-2" data-missing-panel>
          <li v-for="gap in missing" :key="gap.key" class="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-sm border border-dashed border-line-strong px-3 py-2.5">
            <span class="text-[13px] font-medium text-foreground">{{ gap.label }}</span>
            <span class="min-w-0 text-[13px] leading-5 text-muted-foreground">{{ gap.how }}</span>
            <Button variant="link" size="xs" class="ml-auto px-0" as-child>
              <RouterLink :to="gap.action.to">{{ gap.action.label }}</RouterLink>
            </Button>
          </li>
        </ul>
        <p v-else class="text-[13px] leading-6 text-muted-foreground">
          <template v-if="unanalysed.length">
            {{ unanalysed.map((row) => `${row.trait.name}（${row.missing?.label ?? '缺对照材料'}）`).join('、') }}没有分析到。
          </template>
          <template v-else>八项特征在现有材料上都已分析。</template>
        </p>

        <button
          v-if="result.excluded_count"
          type="button"
          class="mt-3 flex w-full items-center gap-2 border-t border-border pt-3 text-left text-[13px] font-medium text-foreground"
          :aria-expanded="excludedOpen"
          @click="excludedOpen = !excludedOpen"
        >
          <ChevronDown :size="15" :stroke-width="1.75" class="shrink-0 text-muted-foreground transition-transform duration-200" :class="excludedOpen ? 'rotate-180' : ''" aria-hidden="true" />
          相似但不计入的段落
          <span class="num text-xs font-normal text-muted-foreground">{{ result.excluded_count }} 处</span>
        </button>
        <ul v-if="excludedOpen" class="mt-2 flex flex-col gap-1.5">
          <li v-for="(note, index) in result.excluded_notes" :key="index" class="flex gap-2 text-[13px] leading-[1.7] text-muted-foreground">
            <span class="mt-2 size-1 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
            {{ note }}
          </li>
        </ul>
      </Panel>
    </template>

    <RelationGroupDrawer v-model:open="drawerOpen" :project-id="projectId" :group-id="drawerGroupId" :focus-clue-id="drawerFocusClueId" :can-review="canReview" />
  </div>
</template>
