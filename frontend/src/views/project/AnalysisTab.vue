<script setup lang="ts">
/**
 * 项目的“分析”页签。两个阶段：标前看采购文件排他性，标中看投标文件围标串标。
 * 四个看法：结论与线索、实体关系、对照、全链路；阶段、看法与选中的历史运行都写在地址里。
 * 顶部一条运行信息带（完成时间 + 报告入口）与可折叠的“近期运行记录”；具体版面在 MidStage 与 PreStage。
 */
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { ChevronDown } from '@lucide/vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import DocumentViewerHost from '@/components/project/DocumentViewerHost.vue'
import EntitiesTab from '@/views/project/EntitiesTab.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradePill from '@/components/common/GradePill.vue'
import MidStage from '@/components/analysis/MidStage.vue'
import CompareView from '@/views/project/CompareView.vue'
import PreStage from '@/components/analysis/PreStage.vue'
import TraceView from '@/components/analysis/TraceView.vue'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { useAnalysis, useProgress, useProject, useRunTenderCheck, useRuns, useTenderCheck } from '@/composables/useData'
import { useAuth } from '@/composables/useAuth'
import { runsApi } from '@/lib/api/inspection'
import { openAssistant } from '@/lib/assistantBridge'
import { STAGES, type AnalysisStage } from '@/lib/traits'
import type { RunningAnalysis } from '@/lib/types/analysis'

const props = defineProps<{ projectId: string }>()
const router = useRouter()
const route = useRoute()

/* ---------------------------------- 阶段 ---------------------------------- */

const stageInRoute = computed<AnalysisStage | null>(() => (route.query.stage === 'pre' || route.query.stage === 'mid' ? route.query.stage : null))
const defaultStage = ref<AnalysisStage>('mid')
const stage = computed<AnalysisStage>(() => stageInRoute.value ?? defaultStage.value)

function setStage(next: AnalysisStage) {
  selectedRunId.value = ''
  if (next === 'pre' && (view.value === 'relations' || view.value === 'compare')) view.value = 'clues'
  void router.replace({ query: { ...route.query, stage: next === defaultStage.value ? undefined : next, view: view.value === 'clues' ? undefined : view.value } })
}

/* ---------------------------------- 看法 ---------------------------------- */

const VIEWS = ['clues', 'relations', 'compare', 'trace'] as const
type View = (typeof VIEWS)[number]
const viewOf = (value: unknown): View => (VIEWS.includes(value as View) ? (value as View) : 'clues')
const view = ref<View>(viewOf(route.query.view))
const viewOptions = computed(() =>
  stage.value === 'mid'
    ? [
        { value: 'clues', label: '结论与线索' },
        { value: 'relations', label: '实体关系' },
        { value: 'compare', label: '对照' },
        { value: 'trace', label: '全链路' },
      ]
    : [
        { value: 'clues', label: '结论与线索' },
        { value: 'trace', label: '全链路' },
      ],
)
function setView(next: View) {
  view.value = next
  void router.replace({ query: { ...route.query, view: next === 'clues' ? undefined : next } })
}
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

/** 本次运行的追溯记录（六段链路 + 步骤），供能力条与分析过程使用 */
const traceRunId = computed(
  () => (stage.value === 'mid' ? midResult.data.value?.run_id : tenderCheck.data.value?.status === 'done' ? tenderCheck.data.value.run_id : null) ?? null,
)
const traceQuery = useQuery({
  queryKey: computed(() => ['run-trace', traceRunId.value]),
  queryFn: () => runsApi.trace(traceRunId.value!),
  enabled: computed(() => Boolean(traceRunId.value)),
})
const traceLinks = computed(() => traceQuery.data.value?.links ?? null)
const traceSteps = computed(() => traceQuery.data.value?.steps ?? null)

/** 近期运行记录：当前阶段的所有运行，标出哪一次是当前展示 */
const historyRows = computed(() =>
  [...runList.value]
    .filter((run) => stageOf(run) === stage.value)
    .sort((a, b) => new Date(b.finished_at ?? b.started_at).getTime() - new Date(a.finished_at ?? a.started_at).getTime()),
)
const GRADE_TONE: Record<string, string> = {
  重点核查: 'text-grade-high',
  重点关注: 'text-grade-high',
  疑似异常: 'text-grade-suspect',
  疑似风险: 'text-grade-suspect',
  一般关注: 'text-grade-watch',
  未发现异常: 'text-grade-ok',
  暂无法评级: 'text-grade-pending',
}
const MODE_LABEL: Record<string, string> = { 'rule+model': '规则加智能体意见', rule: '仅规则' }

const traceJump = ref(false)
function onTraceClue() {
  if (stage.value !== 'pre') return
  traceJump.value = true
  view.value = 'clues'
  void router.replace({ query: { ...route.query, view: undefined } })
}

/* ---------------------------------- 向智能体提问 ---------------------------------- */

function ask() {
  const name = project.data.value?.name ?? '这个项目'
  openAssistant(
    stage.value === 'pre'
      ? { projectId: props.projectId, question: `请梳理${name}招标文件里限制公平竞争的条款，并给出修改建议与法规依据。` }
      : {
          projectId: props.projectId,
          question: `请说明${name}评为${midResult.data.value?.grade ?? '当前等级'}的依据：哪几项特征最突出，下一步先核实什么。`,
        },
  )
}

/* ---------------------------------- 开始分析与进度 ------------------------------- */

const { mutate: runTender } = useRunTenderCheck(() => props.projectId)
function startTender() {
  runTender(undefined, {
    onSuccess: () => {
      toastSuccess('已开始分析招标文件')
    },
    onError: () => {
      toastError('招标文件分析未能启动')
    },
  })
}
const toastSuccess = (text: string) => toast.success(text, { description: '结论与问题条款清单会在这里更新' })
const toastError = (text: string) => toast.error(text, { description: '请确认已上传招标文件后重试' })

const queryClient = useQueryClient()
watch(
  () => progress.data.value,
  (now, prev) => {
    if (prev && !now) {
      for (const key of ['analysis', 'runs', 'project', 'overview', 'run-trace'] as const) void queryClient.invalidateQueries({ queryKey: [key] })
    }
  },
)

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

/** 地址里带的线索编号与投标人筛选（总览/搜索进入） */
const focusClueId = computed(() => (typeof route.query.clue === 'string' ? route.query.clue : null))
const filterBidder = computed(() => (typeof route.query.bidder === 'string' ? route.query.bidder : null))
function clearFilter() {
  const query = { ...route.query }
  delete query.bidder
  void router.replace({ query })
}

function shortTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
</script>

<template>
  <div class="flex flex-col" data-analysis-tab>
    <!-- 工具栏：左阶段切换，右看法切换 -->
    <div class="analysis-bar">
      <div class="stage-switch" role="group" aria-label="分析阶段">
        <button
          v-for="item in STAGES"
          :key="item.key"
          type="button"
          :aria-pressed="stage === item.key"
          @click="setStage(item.key)"
        >
          {{ item.short }} · {{ item.name }}
        </button>
      </div>
      <div class="view-switch" role="group" aria-label="分析视图">
        <button
          v-for="option in viewOptions"
          :key="option.value"
          type="button"
          :aria-pressed="view === option.value"
          @click="setView(option.value as View)"
        >
          {{ option.label }}
        </button>
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <button type="button" class="history-trigger">
              分析历史
              <ChevronDown :size="13" :stroke-width="1.75" aria-hidden="true" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" class="w-88">
            <DropdownMenuItem v-for="run in stageRuns" :key="run.id" :disabled="run.status === 'running'" class="gap-2" @click="selectRun(run.id)">
              <span class="num text-[13px]">{{ shortTime(run.started_at) }}</span>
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

    <!-- 运行信息带 -->
    <div class="analysis-run-meta">
      <span v-if="selectedRun && selectedRun.status === 'finished'">
        已完成 · <span class="num">{{ shortTime(selectedRun.started_at) }}–{{ shortTime(selectedRun.finished_at) }}</span>
      </span>
      <span v-else-if="selectedRun && selectedRun.status === 'running'">分析中 · {{ selectedRun.step_name || '正在分析' }}</span>
      <span v-else>还没有完成的分析</span>
      <RouterLink v-if="stage === 'mid'" :to="`/projects/${projectId}/report`">查看报告与复核记录</RouterLink>
      <button v-else type="button" @click="setView('trace')">查看标前分析过程</button>
    </div>

    <!-- 近期运行记录（折叠） -->
    <details v-if="historyRows.length" class="run-history">
      <summary>近期运行记录 <span class="num">{{ historyRows.length }} 次</span></summary>
      <div class="run-history-wrap">
        <table class="run-history-table">
          <thead>
            <tr>
              <th>完成时间</th>
              <th>阶段</th>
              <th>结论</th>
              <th class="r">线索</th>
              <th>分析方法</th>
              <th>本页状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="run in historyRows" :key="run.id">
              <td class="num">{{ shortTime(run.finished_at ?? run.started_at) }}</td>
              <td>{{ stageOf(run) === 'pre' ? '标前' : '标中' }}</td>
              <td>
                <span v-if="run.grade" :class="GRADE_TONE[run.grade] ?? 'text-muted-foreground'" class="font-medium">{{ run.grade }}</span>
                <span v-else class="text-muted-foreground">—</span>
              </td>
              <td class="r num">{{ run.finding_count ?? 0 }}</td>
              <td>{{ run.mode ? (MODE_LABEL[run.mode] ?? run.mode) : '—' }}</td>
              <td>
                <b v-if="selectedRun && run.id === selectedRun.id" class="run-current">当前展示</b>
                <span v-else class="text-muted-foreground">历史记录</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>历史表只读；工作区展示各阶段当前选中的运行，不把历史记录伪装成新的分析。</p>
    </details>

    <EntitiesTab v-if="view === 'relations'" :project-id="projectId" />

    <CompareView v-else-if="view === 'compare'" :project-id="projectId" />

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
      :links="traceLinks"
      :trace-steps="traceSteps"
      :focus-clue-id="focusClueId"
      :filter-bidder="filterBidder"
      @ask="ask"
      @trace="setView('trace')"
      @retry="midResult.refetch()"
      @clear-filter="clearFilter"
    />

    <PreStage
      v-else-if="view === 'clues'"
      :project-id="projectId"
      :check="tenderCheck.data.value ?? null"
      :loading="preLoading"
      :error="preError"
      :can-review="canReview"
      :historical="historical"
      :starting="false"
      :links="traceLinks"
      :trace-steps="traceSteps"
      :focus-issue-id="traceJump ? focusClueId : null"
      @ask="ask"
      @trace="setView('trace')"
      @run="startTender"
      @retry="tenderCheck.refetch()"
    />
  </div>

  <DocumentViewerHost />
</template>

<style scoped>
.analysis-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 24px;
  margin-bottom: 12px;
}
.stage-switch {
  display: inline-flex;
  gap: 3px;
  padding: 3px;
  border-radius: 6px;
  background: #eff2f6;
}
.stage-switch button {
  height: 32px;
  padding: 8px 12px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #67778d;
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
  line-height: 1;
}
.stage-switch button[aria-pressed='true'] {
  background: var(--primary);
  color: #fff;
  font-weight: 500;
}
.view-switch {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: auto;
  padding: 3px;
  border-radius: 6px;
  background: #eff2f6;
}
.view-switch button {
  height: 32px;
  padding: 0 13px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #67778d;
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
}
.view-switch button[aria-pressed='true'] {
  background: #fff;
  color: var(--primary);
  font-weight: 600;
}
.view-switch .history-trigger {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: 6px;
  color: #465365;
  background: #fff;
}
.analysis-run-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 20px;
  margin: -4px 0 14px;
  color: #6e7e95;
  font-size: 12px;
}
.analysis-run-meta a,
.analysis-run-meta button {
  margin-left: auto;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--primary);
  font-size: 13px;
  cursor: pointer;
}
.run-history {
  margin-bottom: 16px;
  border: 1px solid #dfe4eb;
  border-radius: 10px;
  background: #fff;
  box-shadow: var(--shadow-card);
}
.run-history summary {
  padding: 13px 18px;
  color: #41546f;
  font-size: 13px;
  cursor: pointer;
}
.run-history summary span {
  margin-left: 8px;
  color: #728197;
}
.run-history-wrap {
  max-height: 300px;
  overflow: auto;
  border-top: 1px solid #e4e8ee;
}
.run-history-table {
  width: 100%;
  border-collapse: collapse;
}
.run-history-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 9px 16px;
  background: #f7f8fa;
  color: #667386;
  font-size: 12px;
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}
.run-history-table th.r,
.run-history-table td.r {
  text-align: right;
}
.run-history-table td {
  padding: 10px 16px;
  border-top: 1px solid #edf0f4;
  font-size: 13px;
}
.run-history > p {
  padding: 10px 18px;
  border-top: 1px solid #e7ebf0;
  color: #738297;
  font-size: 12px;
}
.run-current {
  color: var(--primary);
  font-weight: 500;
}
</style>
