<script setup lang="ts">
/**
 * 项目的“分析”页签：哪几家可能是一组，依据是什么。
 * 左边 7 列是结论与关联组，右边 5 列是示波屏上的关系图谱与分析过程。
 * 分析进行中时，结论卡的位置换成七步进度，图谱随步数逐步点亮。
 */
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/vue-query'
import { Check, ChevronDown, History, Play, ScanSearch } from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import DocumentViewerHost from '@/components/project/DocumentViewerHost.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import Panel from '@/components/common/Panel.vue'
import CapabilityCoverage from '@/components/analysis/CapabilityCoverage.vue'
import GroupCard from '@/components/analysis/GroupCard.vue'
import RelationGroupDrawer from '@/views/project/RelationGroupDrawer.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Skeleton } from '@/components/ui/skeleton'
import CategoryBars, { type CategoryRow } from '@/components/viz/CategoryBars.vue'
import GradeRing from '@/components/viz/GradeRing.vue'
import ProgressSteps from '@/components/viz/ProgressSteps.vue'
import ReasoningTimeline from '@/components/viz/ReasoningTimeline.vue'
import RelationGraph from '@/components/viz/RelationGraph.vue'
import { useAuth } from '@/composables/useAuth'
import { useAnalysis, useMaterials, useProgress, useProject, useRuns, useStartAnalysis, useTenderCheck } from '@/composables/useData'
import { analysisSource } from '@/lib/data'
import { CATEGORY_NAME, gradeRank } from '@/lib/grades'
import { formatTime } from '@/lib/format'
import type {
  AnalysisResult,
  CategoryKey,
  RelationGraphEdge,
  RelationGraphNode,
  RunningAnalysis,
} from '@/lib/types/analysis'

const props = defineProps<{ projectId: string }>()
const router = useRouter()

/* ---------------------------------- 取数 ---------------------------------- */

const latest = useAnalysis(() => props.projectId)
const materialsQuery = useMaterials(() => props.projectId)
const tenderCheck = useTenderCheck(() => props.projectId)
const progress = useProgress(() => props.projectId)
const runs = useRuns(() => props.projectId)
const project = useProject(() => props.projectId)
const auth = useAuth()

/** 分析历史：切到哪一次看哪一次；空串表示最近一次 */
const selectedRunId = ref('')
const history = useQuery({
  queryKey: computed(() => ['analysis', props.projectId, selectedRunId.value]),
  queryFn: () => analysisSource.getAnalysis(props.projectId, selectedRunId.value || undefined),
  enabled: computed(() => Boolean(selectedRunId.value)),
  placeholderData: keepPreviousData,
})

const result = computed<AnalysisResult | null>(() =>
  selectedRunId.value ? history.data.value ?? null : latest.data.value ?? null,
)
const loading = computed(() => (selectedRunId.value ? history.isPending.value : latest.isPending.value))
const error = computed(() => (selectedRunId.value ? history.error.value : latest.error.value))
function retry() {
  if (selectedRunId.value) void history.refetch()
  else void latest.refetch()
}

const progressData = computed<RunningAnalysis | null>(() => progress.data.value ?? null)
const running = computed(() => Boolean(progressData.value))

const runList = computed(() => runs.data.value ?? [])
const showHistory = computed(() => runList.value.length > 1)
const selectedRun = computed(() => {
  if (selectedRunId.value) return runList.value.find((run) => run.id === selectedRunId.value) ?? null
  return runList.value.find((run) => run.status === 'finished') ?? runList.value[0] ?? null
})
function selectRun(id: string) {
  const latestId = runList.value.find((run) => run.status === 'finished')?.id ?? runList.value[0]?.id ?? ''
  selectedRunId.value = id === latestId ? '' : id
}

/** 复核权限：内置项目直接显示复核条；其余按当前用户的权限点 */
const canReview = computed(() => {
  const detail = project.data.value
  if (detail?.source === 'fixture') return true
  return auth.has('finding.review')
})

/* ---------------------------------- 关联组 ---------------------------------- */

const sortedGroups = computed(() =>
  (result.value?.groups ?? [])
    .filter((group) => group.review.verdict !== 'excluded')
    .sort((a, b) => gradeRank(a.grade) - gradeRank(b.grade) || b.clue_count - a.clue_count),
)
const excludedGroups = computed(() => (result.value?.groups ?? []).filter((group) => group.review.verdict === 'excluded'))
const allGroups = computed(() => [...sortedGroups.value, ...excludedGroups.value])
const topGroup = computed(() => sortedGroups.value[0] ?? null)
const analysed = computed(() => result.value !== null)

const unanalysedCount = computed(() => (result.value?.categories ?? []).filter((item) => item.status === 'unanalysed').length)
const missing = computed(() => result.value?.missing ?? [])

const groupsPanel = ref<HTMLElement | null>(null)
const categoriesPanel = ref<HTMLElement | null>(null)
function scrollTo(el: HTMLElement | null) {
  el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

/* ---------------- 抽屉与卡片联动 ---------------- */

const drawerOpen = ref(false)
const drawerGroupId = ref<string | null>(null)
const drawerFocusClueId = ref<string | null>(null)
function openGroup(groupId: string, clueId: string | null = null) {
  drawerGroupId.value = groupId
  drawerFocusClueId.value = clueId
  drawerOpen.value = true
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

/* ---------------------------------- 图谱 ---------------------------------- */

const graph = computed(() => (running.value ? progressData.value?.graph ?? null : result.value?.graph ?? null))
const reveal = computed(() => {
  const current = progressData.value
  if (running.value && current) return Math.min(1, current.step / Math.max(1, current.step_count))
  return 1
})
function groupOfClue(clueId?: string) {
  if (!clueId) return null
  return result.value?.groups.find((group) => group.clues.some((clue) => clue.id === clueId)) ?? null
}
function onNode(node: RelationGraphNode) {
  const bidderId = node.bidder_id ?? null
  const group = bidderId
    ? result.value?.groups.find((item) => item.bidder_ids.includes(bidderId)) ?? null
    : null
  const edge = result.value?.graph.edges.find((item) => item.source === node.id || item.target === node.id)
  const found = group ?? groupOfClue(edge?.clue_ids[0])
  if (found) focusGroup(found.id)
}
function onEdge(edge: RelationGraphEdge) {
  const group = groupOfClue(edge.clue_ids[0])
  if (group) openGroup(group.id, edge.clue_ids[0] ?? null)
}

const lastFinishedRun = computed(() => runList.value.find((run) => run.status === 'finished') ?? null)
const judgedCount = computed(() => {
  const judgement = result.value?.judgement
  return judgement ? judgement.supported + judgement.overruled + judgement.doubtful : 0
})
/** 屏上状态行的时间：12-07 15:42 */
function shortTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/* ---------------------------------- 分析过程 ---------------------------------- */

const timeline = computed(() => (running.value ? progressData.value?.timeline ?? [] : result.value?.timeline ?? []))
const timelineReveal = computed(() => {
  if (!running.value) return 99
  const current = progressData.value
  if (!current) return 0
  const steps = timeline.value
  const main = steps.at(-1)?.kind === 'missing' ? steps.length - 1 : steps.length
  return Math.max(1, Math.round((current.step / Math.max(1, current.step_count)) * main))
})
function onTimelineEvidence(evidenceId: string) {
  const group = result.value?.groups.find((item) => item.clues.some((clue) => clue.evidence.some((evidence) => evidence.id === evidenceId)))
  const clue = group?.clues.find((item) => item.evidence.some((evidence) => evidence.id === evidenceId))
  if (group && clue) openGroup(group.id, clue.id)
}

const excludedOpen = ref(false)

/* ---------------------------------- 开始分析与进度 ------------------------------- */

const { mutate: startAnalysis, isPending: starting } = useStartAnalysis(() => props.projectId)
function start() {
  selectedRunId.value = ''
  startAnalysis(undefined, {
    onSuccess: () => toast.success('已开始分析，七步做完后这里会更新结论与图谱'),
    onError: () => toast.error('没有开始成功，请稍后再试'),
  })
}

const queryClient = useQueryClient()
/** 进行中的分析跑完：让分析、历史与项目状态重新取一次 */
watch(progressData, (now, prev) => {
  if (prev && !now) {
    for (const key of ['analysis', 'runs', 'project'] as const) {
      void queryClient.invalidateQueries({ queryKey: [key, props.projectId] })
    }
  }
})

/** 已用秒数每秒在走：从开始时间推算，不依赖两秒一次的进度 */
const nowTick = ref(Date.now())
let timer: ReturnType<typeof setInterval> | undefined
watch(running, (value) => {
  if (value) {
    nowTick.value = Date.now()
    timer ??= setInterval(() => {
      nowTick.value = Date.now()
    }, 1000)
  } else if (timer) {
    clearInterval(timer)
    timer = undefined
  }
}, { immediate: true })
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
const elapsed = computed(() => {
  const current = progressData.value
  if (!current) return 0
  return Math.max(0, Math.round((nowTick.value - new Date(current.started_at).getTime()) / 1000))
})
const elapsedText = computed(() => {
  const seconds = elapsed.value
  return `${Math.floor(seconds / 60)} 分 ${String(seconds % 60).padStart(2, '0')} 秒`
})

/* ---------------------------------- 九类特征 ---------------------------------- */

const categoryRows = computed<CategoryRow[]>(() =>
  (result.value?.categories ?? []).map((item) => ({
    key: item.key,
    label: CATEGORY_NAME[item.key],
    hits: item.hits,
    unanalysed: item.status === 'unanalysed',
    hint: item.missing ? `缺${item.missing}；${item.how ?? ''}` : null,
  })),
)
function onCategory(row: CategoryRow) {
  if (row.unanalysed) {
    const gap = missing.value.find((item) => item.categories.includes(row.key as CategoryKey))
    void router.push(gap?.action.to ?? '/rules')
    return
  }
  void router.push('/rules')
}
</script>

<template>
  <div class="flex flex-col gap-4" data-analysis-tab>
    <!-- 页签右上角：分析历史。开始与重新分析在页头，进行中时那里不可点 -->
    <div v-if="showHistory" class="flex flex-wrap items-center justify-end gap-2">
      <DropdownMenu>
        <DropdownMenuTrigger as-child>
          <Button variant="outline" size="sm">
            <History :size="14" :stroke-width="1.75" aria-hidden="true" />
            分析历史
            <ChevronDown :size="13" :stroke-width="1.75" aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" class="w-84">
          <DropdownMenuItem
            v-for="run in runList"
            :key="run.id"
            :disabled="run.status === 'running'"
            class="gap-2"
            @click="selectRun(run.id)"
          >
            <Check v-if="selectedRun && selectedRun.id === run.id" class="size-3.5 text-primary" aria-hidden="true" />
            <span v-else class="size-3.5" aria-hidden="true" />
            <span class="num text-[13px]">{{ formatTime(run.started_at, false) }}</span>
            <span class="text-xs text-muted-foreground">{{ run.status === 'running' ? '分析中' : run.status === 'failed' ? '未完成' : '已完成' }}</span>
            <span class="ml-auto flex items-center gap-2">
              <GradeBadge v-if="run.grade" :grade="run.grade" />
              <span class="num text-xs text-muted-foreground">{{ run.group_count }} 组</span>
            </span>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>

    <ErrorNotice v-if="error" :error="error" @retry="retry" />

    <!-- 加载骨架 -->
    <div v-else-if="loading" class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
      <div class="flex flex-col gap-4 xl:col-span-7">
        <div class="panel p-5"><Skeleton class="h-40 w-full" /></div>
        <div class="panel flex flex-col gap-3 p-5">
          <Skeleton class="h-5 w-44" />
          <Skeleton class="h-28 w-full" />
          <Skeleton class="h-28 w-full" />
        </div>
      </div>
      <div class="flex flex-col gap-4 xl:col-span-5">
        <div class="panel overflow-hidden p-0"><Skeleton class="h-[520px] w-full rounded-none" /></div>
        <div class="panel p-5"><Skeleton class="h-48 w-full" /></div>
      </div>
    </div>

    <!-- 还没有分析过 -->
    <Panel v-else-if="!result && !running">
      <EmptyState
        :icon="ScanSearch"
        title="还没有分析过"
        description="上传齐招标文件、各家投标文件与平台导出表后开始分析，这里会给出哪几家可能是一组、依据是什么、还缺什么。"
      >
        <Button :disabled="starting" @click="start">
          <Play :size="15" :stroke-width="1.75" aria-hidden="true" />
          {{ starting ? '正在开始…' : '开始分析' }}
        </Button>
      </EmptyState>
    </Panel>

    <template v-else>
      <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
        <!-- 左：结论与关联组 -->
        <div class="flex min-w-0 flex-col gap-4 xl:col-span-7">
          <!-- 分析进行中：结论卡的位置换成进度 -->
          <Panel v-if="running" title="分析进行中" :description="`第 ${progressData?.step ?? 0} 步 · 共 ${progressData?.step_count ?? 7} 步 · ${progressData?.step_name ?? ''}`">
            <template #actions>
              <span class="num text-xs text-muted-foreground">已用 {{ elapsedText }}</span>
            </template>
            <ProgressSteps v-if="progressData" :steps="progressData.steps" :elapsed="elapsed" />
          </Panel>

          <!-- 结论卡 -->
          <Panel v-else-if="result" title="分析结论" description="取证据最充分的那个关联组">
            <div class="flex flex-col items-center gap-5 sm:flex-row">
              <GradeRing :grade="result.grade" :size="132" caption="项目风险等级" class="shrink-0" />
              <p class="min-w-0 flex-1 text-pretty text-sm leading-[1.8] text-foreground">{{ result.conclusion }}</p>
            </div>
            <div class="mt-4 grid grid-cols-[1fr_1.5fr_1fr] divide-x divide-border border-t border-border pt-3">
              <button type="button" class="flex min-w-0 flex-col items-center gap-1 rounded-sm px-3 py-1 text-center transition-colors duration-150 hover:bg-muted/60 disabled:opacity-40" @click="scrollTo(groupsPanel)">
                <span class="num text-2xl font-semibold text-foreground">{{ sortedGroups.length }}</span>
                <span class="text-xs text-muted-foreground">发现的关联组</span>
              </button>
              <button
                type="button"
                class="flex min-w-0 flex-col items-center gap-1 rounded-sm px-3 py-1 text-center transition-colors duration-150 hover:bg-muted/60 disabled:opacity-40 disabled:hover:bg-transparent"
                :disabled="!topGroup"
                @click="topGroup && openGroup(topGroup.id)"
              >
                <span class="line-clamp-2 text-pretty text-[13px] leading-snug text-foreground">{{ topGroup?.hardest.text ?? '—' }}</span>
                <span class="text-xs text-muted-foreground">最硬的一条证据</span>
              </button>
              <button type="button" class="flex min-w-0 flex-col items-center gap-1 rounded-sm px-3 py-1 text-center transition-colors duration-150 hover:bg-muted/60" @click="scrollTo(categoriesPanel)">
                <span class="num text-2xl font-semibold text-foreground">{{ unanalysedCount }}</span>
                <span class="text-xs text-muted-foreground">类未分析</span>
              </button>
            </div>
          </Panel>

          <!-- 能力覆盖：五条产品能力在这个项目里用上了几条 -->
          <CapabilityCoverage
            :project-id="projectId"
            :analysis="result"
            :materials="materialsQuery.data.value ?? null"
            :tender-checked="tenderCheck.data.value?.status === 'done'"
          />

          <!-- 关联组列表 -->
          <div ref="groupsPanel" class="scroll-mt-20">
            <Panel
              title="关联组"
              :description="analysed ? `按等级与证据从重到轻${excludedGroups.length ? `，${excludedGroups.length} 个已排除` : ''}` : '分析进行中，完成后出现在这里'"
            >
              <div v-if="!analysed && running" class="flex flex-col gap-3">
                <Skeleton v-for="index in 2" :key="index" class="h-36 w-full" />
              </div>

              <!-- 分析过但没有发现：说明查了什么、为什么没有 -->
              <div v-else-if="analysed && !allGroups.length" class="flex items-start gap-3 py-1">
                <span class="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground">
                  <ScanSearch :size="18" :stroke-width="1.75" aria-hidden="true" />
                </span>
                <div class="min-w-0">
                  <p class="text-[15px] font-medium text-foreground">没有发现关联组</p>
                  <p class="mt-1 text-sm leading-[1.7] text-muted-foreground">{{ result?.conclusion }}</p>
                  <ul v-if="result?.timeline.some((step) => step.kind === 'evidence')" class="mt-2.5 flex flex-col gap-1.5">
                    <li
                      v-for="step in result.timeline.filter((item) => item.kind === 'evidence')"
                      :key="step.id"
                      class="flex gap-2 text-[13px] leading-[1.7] text-muted-foreground"
                    >
                      <span class="mt-2 size-1 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
                      {{ step.text }}
                    </li>
                  </ul>
                </div>
              </div>

              <div v-else-if="allGroups.length" class="flex flex-col gap-3">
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
          </div>

          <!-- 九类特征 -->
          <div ref="categoriesPanel" class="scroll-mt-20">
            <Panel title="九类特征" description="已分析的显示命中数，未分析的写明缺什么、怎么补">
              <CategoryBars v-if="categoryRows.length" :rows="categoryRows" @select="onCategory" />
              <div v-else class="flex flex-col gap-2">
                <Skeleton v-for="index in 6" :key="index" class="h-6 w-full" />
              </div>
              <div v-if="missing.length" class="mt-3 flex flex-col gap-2 border-t border-border pt-3">
                <div
                  v-for="gap in missing"
                  :key="gap.key"
                  class="flex flex-wrap items-center gap-x-2 gap-y-1 rounded-sm border border-dashed border-line-strong px-3 py-2"
                >
                  <span class="text-[13px] font-medium text-foreground">{{ gap.label }}</span>
                  <span class="text-xs text-muted-foreground">{{ gap.how }}</span>
                  <Button variant="link" size="xs" class="ml-auto px-0" as-child>
                    <RouterLink :to="gap.action.to">{{ gap.action.label }}</RouterLink>
                  </Button>
                </div>
              </div>
            </Panel>
          </div>
        </div>

        <!-- 右：示波屏与分析过程 -->
        <div class="flex min-w-0 flex-col gap-4 xl:col-span-5">
          <Panel title="关系图谱" description="点连线看这一组的依据，点投标人高亮它所在的关联组" flush>
            <RelationGraph
              v-if="graph"
              :graph="graph"
              :top-inset="40"
              :height="520"
              :reveal="reveal"
              :active="running"
              enter
              @node="onNode"
              @edge="onEdge"
            >
              <template #status>
                <span v-if="running" class="inline-flex items-center gap-1.5 text-xs text-ink-text-dim">
                  <span class="size-1.5 animate-pulse rounded-full bg-signal" aria-hidden="true" />
                  分析中 · 第 <span class="num">{{ progressData?.step ?? 0 }}</span> 步
                </span>
                <span v-else class="text-xs text-ink-text-dim">
                  最近分析 <span class="num">{{ shortTime(lastFinishedRun?.started_at ?? result?.finished_at) }}</span><template v-if="judgedCount"> · 模型判断了 <span class="num">{{ judgedCount }}</span> 条线索</template>
                </span>
              </template>
            </RelationGraph>
            <div v-else class="flex h-[520px] items-center justify-center text-sm text-muted-foreground">
              图谱在分析完成后画出
            </div>
          </Panel>

          <Panel title="分析过程" description="提出了什么假设、查了什么、得到什么结论、还缺什么">
            <ReasoningTimeline :steps="timeline" :reveal="timelineReveal" @evidence="onTimelineEvidence" />

            <!-- 排除的相似 -->
            <div v-if="result?.excluded_count" class="mt-4 border-t border-border pt-3">
              <button
                type="button"
                class="flex w-full items-center gap-2 text-left text-[13px] font-medium text-foreground"
                :aria-expanded="excludedOpen"
                @click="excludedOpen = !excludedOpen"
              >
                <ChevronDown
                  :size="15"
                  :stroke-width="1.75"
                  class="shrink-0 text-muted-foreground transition-transform duration-200"
                  :class="excludedOpen ? 'rotate-180' : ''"
                  aria-hidden="true"
                />
                排除的相似
                <span class="num text-xs font-normal text-muted-foreground">{{ result.excluded_count }} 处不计入</span>
              </button>
              <ul v-if="excludedOpen" class="mt-2.5 flex flex-col gap-1.5">
                <li
                  v-for="(note, index) in result.excluded_notes"
                  :key="index"
                  class="flex gap-2 text-[13px] leading-[1.7] text-muted-foreground"
                >
                  <span class="mt-2 size-1 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
                  {{ note }}
                </li>
              </ul>
            </div>
          </Panel>
        </div>
      </div>

      <!-- 页脚提示：还缺什么数据 -->
      <div v-if="missing.length" class="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card px-4 py-3">
        <p class="text-[13px] text-muted-foreground">
          还缺 <span class="num font-medium text-foreground">{{ missing.length }}</span> 项数据，补齐后能多分析几类。
        </p>
        <Button variant="outline" size="sm" as-child>
          <RouterLink :to="`/projects/${props.projectId}/materials`">去材料页</RouterLink>
        </Button>
      </div>
    </template>
  </div>

  <DocumentViewerHost />
  <RelationGroupDrawer
    v-model:open="drawerOpen"
    :project-id="props.projectId"
    :group-id="drawerGroupId"
    :focus-clue-id="drawerFocusClueId"
    :can-review="canReview"
  />
</template>
