<script setup lang="ts">
/**
 * 项目的“分析”页签。两个阶段：标前看采购文件排他性，标中看投标文件围标串标，各有结论、特征命中与线索清单。
 * 另有两个看法：实体关系（投标人之间的关系图谱）与全链路（这一次分析的六个环节各做了什么）。
 * 阶段、看法与选中的历史运行都写在地址里，分享出去能回到同一处。
 * 页面本身只管切换与取数，两个阶段各自的版面在 MidStage 与 PreStage 里。
 */
import { useQueryClient } from '@tanstack/vue-query'
import { Check, ChevronDown, History } from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import DocumentViewerHost from '@/components/project/DocumentViewerHost.vue'
import EntitiesTab from '@/views/project/EntitiesTab.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradePill from '@/components/common/GradePill.vue'
import StageSwitch, { type StageState } from '@/components/analysis/StageSwitch.vue'
import MidStage from '@/components/analysis/MidStage.vue'
import PreStage from '@/components/analysis/PreStage.vue'
import TraceView from '@/components/analysis/TraceView.vue'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Segmented } from '@/components/ui/segmented'
import { useAnalysis, useProgress, useProject, useRunTenderCheck, useRuns, useTenderCheck } from '@/composables/useData'
import { useAuth } from '@/composables/useAuth'
import { formatTime } from '@/lib/format'
import { openAssistant } from '@/lib/assistantBridge'
import { stageMeta, type AnalysisStage } from '@/lib/traits'
import type { RunningAnalysis } from '@/lib/types/analysis'

const props = defineProps<{ projectId: string }>()
const router = useRouter()
const route = useRoute()

/* ---------------------------------- 阶段 ---------------------------------- */

/** 地址里写了阶段就照地址；没写时看这个项目做过哪种分析：做过投标文件分析默认看标中，否则看标前 */
const stageInRoute = computed<AnalysisStage | null>(() => (route.query.stage === 'pre' || route.query.stage === 'mid' ? route.query.stage : null))
const defaultStage = ref<AnalysisStage>('mid')
const stage = computed<AnalysisStage>(() => stageInRoute.value ?? defaultStage.value)

function setStage(next: AnalysisStage) {
  selectedRunId.value = ''
  // 切到标前后“实体关系”不适用，回到结论与线索
  if (next === 'pre' && view.value === 'relations') view.value = 'clues'
  void router.replace({ query: { ...route.query, stage: next === defaultStage.value ? undefined : next, view: view.value === 'clues' ? undefined : view.value } })
}

/* ---------------------------------- 看法 ---------------------------------- */

const VIEWS = ['clues', 'relations', 'trace'] as const
type View = (typeof VIEWS)[number]
const viewOf = (value: unknown): View => (VIEWS.includes(value as View) ? (value as View) : 'clues')
const view = ref<View>(viewOf(route.query.view))
const viewOptions = computed(() =>
  stage.value === 'mid'
    ? [
        { value: 'clues', label: '结论与线索' },
        { value: 'relations', label: '实体关系' },
        { value: 'trace', label: '全链路' },
      ]
    : [
        { value: 'clues', label: '结论与线索' },
        { value: 'trace', label: '全链路' },
      ],
)
const viewModel = computed({
  get: () => view.value,
  set: (value: string) => {
    view.value = viewOf(value)
    void router.replace({ query: { ...route.query, view: view.value === 'clues' ? undefined : view.value } })
  },
})
watch(
  () => route.query.view,
  (value) => {
    view.value = viewOf(value)
  },
)

/* ---------------------------------- 取数 ---------------------------------- */

const runs = useRuns(() => props.projectId)
const progress = useProgress(() => props.projectId)
const project = useProject(() => props.projectId)
const auth = useAuth()

const runList = computed(() => runs.data.value ?? [])
const stageOf = (run: { stage?: AnalysisStage }): AnalysisStage => run.stage ?? 'mid'
const midRuns = computed(() => runList.value.filter((run) => stageOf(run) === 'mid'))
const preRuns = computed(() => runList.value.filter((run) => stageOf(run) === 'pre'))

// 默认看哪个阶段：做过投标文件分析就看标中
watch(
  runList,
  (list) => {
    if (!stageInRoute.value) defaultStage.value = list.some((run) => stageOf(run) === 'mid') ? 'mid' : 'pre'
  },
  { immediate: true },
)

/** 分析历史：切到哪一次看哪一次；空串表示最近一次 */
const selectedRunId = ref('')
const stageRuns = computed(() => runList.value.filter((run) => stageOf(run) === stage.value))
const showHistory = computed(() => stageRuns.value.filter((run) => run.status === 'finished').length > 1)
const selectedRun = computed(() => {
  if (selectedRunId.value) return stageRuns.value.find((run) => run.id === selectedRunId.value) ?? null
  return stageRuns.value.find((run) => run.status === 'finished') ?? stageRuns.value[0] ?? null
})
function selectRun(id: string) {
  const latestId = stageRuns.value.find((run) => run.status === 'finished')?.id ?? ''
  selectedRunId.value = id === latestId ? '' : id
}

const selectedRunIdOfStage = computed(() => (selectedRunId.value ? selectedRunId.value : undefined))
const midResult = useAnalysis(() => props.projectId, () => (stage.value === 'mid' ? selectedRunIdOfStage.value : undefined))
const tenderCheck = useTenderCheck(() => props.projectId, () => (stage.value === 'pre' ? selectedRunIdOfStage.value : undefined))

const midLoading = computed(() => midResult.isPending.value && !selectedRunId.value)
const midError = computed(() => midResult.error.value && !selectedRunId.value)
const preLoading = computed(() => tenderCheck.isLoading.value && !selectedRunId.value)
const preError = computed(() => tenderCheck.error.value && !selectedRunId.value)

/* 阶段切换上的状态：没分析过、分析中、最近一次的结论 */
const stageState = computed<Record<AnalysisStage, StageState>>(() => {
  const latestMid = midRuns.value.find((run) => run.status === 'finished')
  const latestPre = preRuns.value.find((run) => run.status === 'finished')
  return {
    mid: {
      never: midRuns.value.length === 0,
      running: Boolean(progress.data.value),
      grade: selectedRunId.value || stage.value !== 'mid' ? (latestMid?.grade ?? null) : (midResult.data.value?.grade ?? latestMid?.grade ?? null),
    },
    pre: {
      never: preRuns.value.length === 0,
      running: preRuns.value.some((run) => run.status === 'running'),
      grade: latestPre?.grade ?? tenderCheck.data.value?.grade ?? null,
    },
  }
})

const traceRunId = computed(() => (stage.value === 'mid' ? midResult.data.value?.run_id : tenderCheck.data.value?.status === 'done' ? tenderCheck.data.value.run_id : null) ?? null)

/** 全链路里点了一条线索：回到结论与线索。标中打开它所在的关联组，标前打开这一条问题条款 */
const pendingClueId = ref<string | null>(null)
function onTraceClue(clueId: string) {
  if (stage.value !== 'pre') return
  view.value = 'clues'
  pendingClueId.value = clueId
  void router.replace({ query: { ...route.query, view: undefined } })
}

/* ---------------------------------- 向智能体提问 ---------------------------------- */

function ask() {
  const name = project.data.value?.name ?? '这个项目'
  openAssistant(
    stage.value === 'pre'
      ? { projectId: props.projectId, question: `${name}的招标文件里，哪些条款限制了公平竞争？修改建议与法规依据是什么？` }
      : {
          projectId: props.projectId,
          question: `${name}的风险等级为什么是${midResult.data.value?.grade ?? '当前等级'}？哪几项特征最突出，下一步先核实什么？`,
        },
  )
}

/* ---------------------------------- 开始分析与进度 ------------------------------- */

const { mutate: runTender, isPending: startingTender } = useRunTenderCheck(() => props.projectId)
function startTender() {
  runTender(undefined, {
    onSuccess: () => toast.success('已开始分析招标文件', { description: '结论与问题条款清单会在这里更新' }),
    onError: () => toast.error('招标文件分析未能启动', { description: '请确认已上传招标文件后重试' }),
  })
}

const queryClient = useQueryClient()
/** 进行中的分析跑完：让分析、历史与项目状态重新取一次 */
watch(
  () => progress.data.value,
  (now, prev) => {
    if (prev && !now) {
      for (const key of ['analysis', 'runs', 'project', 'overview'] as const) void queryClient.invalidateQueries({ queryKey: [key] })
    }
  },
)

/** 已用秒数每秒在走：从开始时间推算，不依赖两秒一次的进度 */
const nowTick = ref(Date.now())
let timer: ReturnType<typeof setInterval> | undefined
watch(
  () => Boolean(progress.data.value),
  (value) => {
    if (value) {
      nowTick.value = Date.now()
      timer ??= setInterval(() => {
        nowTick.value = Date.now()
      }, 1000)
    } else if (timer) {
      clearInterval(timer)
      timer = undefined
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
const elapsed = computed(() => {
  const current = progress.data.value
  if (!current) return 0
  return Math.max(0, Math.round((nowTick.value - new Date(current.started_at).getTime()) / 1000))
})

const canReview = computed(() => {
  const detail = project.data.value
  if (detail?.source === 'fixture') return true
  return auth.has('finding.review')
})
const historical = computed(() => Boolean(selectedRunId.value))
</script>

<template>
  <div class="flex flex-col gap-4" data-analysis-tab>
    <!-- 顶行：左边切阶段，右边切看法与分析历史 -->
    <div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
      <StageSwitch :stage="stage" :state="stageState" @change="setStage" />

      <div class="flex flex-wrap items-center gap-2">
        <Segmented v-model="viewModel" :options="viewOptions" />
        <DropdownMenu v-if="showHistory">
          <DropdownMenuTrigger as-child>
            <Button variant="outline" size="sm">
              <History :size="14" :stroke-width="1.75" aria-hidden="true" />
              分析历史
              <ChevronDown :size="13" :stroke-width="1.75" aria-hidden="true" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-88">
            <DropdownMenuItem v-for="run in stageRuns" :key="run.id" :disabled="run.status === 'running'" class="gap-2" @click="selectRun(run.id)">
              <Check v-if="selectedRun && selectedRun.id === run.id" class="size-3.5 text-primary" aria-hidden="true" />
              <span v-else class="size-3.5" aria-hidden="true" />
              <span class="num text-[13px]">{{ formatTime(run.started_at, false) }} {{ formatTime(run.started_at).slice(11) }}</span>
              <span class="text-xs text-muted-foreground">{{ run.status === 'running' ? '分析中' : run.status === 'failed' ? '未完成' : '已完成' }}</span>
              <span class="ml-auto flex items-center gap-2">
                <span v-if="run.grade" class="text-xs"><GradePill :grade="run.grade" /></span>
                <span class="num text-xs text-muted-foreground">{{ run.finding_count ?? 0 }} 条</span>
              </span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>

    <p class="text-[13px] leading-6 text-muted-foreground">{{ stageMeta(stage).short }} · {{ stageMeta(stage).name }}：{{ stageMeta(stage).question }}</p>

    <EntitiesTab v-if="view === 'relations'" :project-id="projectId" />

    <TraceView v-else-if="view === 'trace' && traceRunId" :project-id="projectId" :run-id="traceRunId" @clue="onTraceClue" />
    <ErrorNotice v-else-if="view === 'trace' && stage === 'mid' && midError" :error="midResult.error.value" @retry="midResult.refetch()" />

    <MidStage
      v-else-if="view === 'clues' && stage === 'mid'"
      :project-id="projectId"
      :result="midResult.data.value ?? null"
      :loading="midLoading"
      :error="midResult.error.value"
      :running="progress.data.value as RunningAnalysis | null"
      :elapsed="elapsed"
      :can-review="canReview"
      :historical="historical"
      @ask="ask"
      @trace="viewModel = 'trace'"
      @retry="midResult.refetch()"
    />

    <PreStage
      v-else-if="view === 'clues'"
      :project-id="projectId"
      :check="tenderCheck.data.value ?? null"
      :loading="preLoading"
      :error="preError"
      :can-review="canReview"
      :historical="historical"
      :starting="startingTender"
      :focus-issue-id="pendingClueId"
      @ask="ask"
      @trace="viewModel = 'trace'"
      @run="startTender"
      @retry="tenderCheck.refetch()"
    />
  </div>

  <DocumentViewerHost />
</template>
