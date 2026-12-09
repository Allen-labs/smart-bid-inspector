<script setup lang="ts">
/**
 * 总览的分析台：左边是一块示波屏，画当前项目的关联图谱；右边自上而下三块：
 * 进行中的分析、需要处理、项目风险。
 * 屏默认显示正在分析的项目，没有正在分析的显示等级最重的那个；
 * 鼠标（或键盘）移到右侧“项目风险”的一行上，屏切到那个项目，图谱重新点亮一遍。
 * 正在分析时图谱按七步逐步点亮、连线流动，已用秒数每秒在走。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AgentMark from '@/components/brand/AgentMark.vue'
import Panel from '@/components/common/Panel.vue'
import CountUp from '@/components/viz/CountUp.vue'
import RelationGraph from '@/components/viz/RelationGraph.vue'
import { GRADE_INFO, gradeColorVar, gradeRank, gradeTone } from '@/lib/grades'
import type { ProjectCard, RelationGraph as GraphModel, RunningAnalysis, TodoItem } from '@/lib/types/analysis'

type OverviewProject = ProjectCard & { graph: GraphModel | null }

const props = defineProps<{ projects: OverviewProject[]; running: RunningAnalysis[]; todo: TodoItem[] }>()

const router = useRouter()

/* ---------------- 屏上显示哪个项目 ---------------- */

// 默认：正在分析的那个；没有正在分析的，读等级最重的
const defaultId = computed(() => {
  const first = props.running[0]
  if (first && props.projects.some((project) => project.id === first.project_id)) return first.project_id
  const heaviest = [...props.projects].sort((a, b) => gradeRank(a.grade) - gradeRank(b.grade))[0]
  return heaviest?.id ?? ''
})

// 鼠标或键盘焦点停在右侧列表的哪一行上
const hoverId = ref<string | null>(null)
const displayedId = computed(() => hoverId.value ?? defaultId.value)
const displayed = computed(() => props.projects.find((project) => project.id === displayedId.value))
const runningForDisplayed = computed(() => props.running.find((run) => run.project_id === displayedId.value) ?? null)

/* ---------------- 图谱的点亮 ---------------- */

const reveal = ref(1)
let frame = 0
const reduceMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

// 切到悬停的项目时，图谱从 0 重新点亮一遍
function playReveal() {
  cancelAnimationFrame(frame)
  if (reduceMotion()) {
    reveal.value = 1
    return
  }
  const start = performance.now()
  const duration = 900
  reveal.value = 0
  const tick = (now: number) => {
    const progress = Math.min(1, (now - start) / duration)
    reveal.value = 1 - Math.pow(1 - progress, 3)
    if (progress < 1) frame = requestAnimationFrame(tick)
  }
  frame = requestAnimationFrame(tick)
}

function settleReveal() {
  cancelAnimationFrame(frame)
  reveal.value = 1
}

watch(displayedId, (_id, previous) => {
  if (previous === undefined) return
  if (hoverId.value && hoverId.value !== defaultId.value) playReveal()
  else settleReveal()
})

onMounted(() => {
  // 进场点亮一遍；正在分析的项目由步数控制，不用它
  if (displayed.value && !runningForDisplayed.value) playReveal()
})
onBeforeUnmount(() => cancelAnimationFrame(frame))

const graph = computed<GraphModel>(() => displayed.value?.graph ?? { nodes: [], edges: [] })
// 正在分析时按步数点亮，连线流动
const effectiveReveal = computed(() => {
  const run = runningForDisplayed.value
  if (!run) return reveal.value
  return Math.min(1, Math.max(0.12, run.step / run.step_count))
})

/* ---------------- 屏的高度跟着右栏走 ---------------- */

// 右栏内容自然高度与 440 取大者：进行中的分析出现时，屏也长一档，六行项目风险都露出来
const rightCol = ref<HTMLElement | null>(null)
const scopeHeight = ref(440)
let observer: ResizeObserver | null = null
onMounted(() => {
  observer = new ResizeObserver((entries) => {
    const height = Math.ceil(entries[0]?.contentRect.height ?? 0)
    scopeHeight.value = Math.max(440, height)
  })
  if (rightCol.value) observer.observe(rightCol.value)
})
onBeforeUnmount(() => observer?.disconnect())

/* ---------------- 已用秒数：每秒在走 ---------------- */

const now = ref(Date.now())
let ticker = 0
onMounted(() => {
  ticker = window.setInterval(() => {
    now.value = Date.now()
  }, 1000)
})
onBeforeUnmount(() => window.clearInterval(ticker))

const elapsedOf = (run: RunningAnalysis) => {
  const started = new Date(run.started_at).getTime()
  if (Number.isNaN(started)) return run.elapsed_seconds
  return Math.max(run.elapsed_seconds, Math.floor((now.value - started) / 1000))
}

/* ---------------- 屏上的文字与右侧列表 ---------------- */

const scopeGrade = computed(() => displayed.value?.grade ?? null)
const chipColor = computed(() => `var(--scope-${gradeTone(scopeGrade.value)})`)
const hardestLine = computed(() => {
  const project = displayed.value
  if (!project) return ''
  if (project.hardest_evidence) return project.hardest_evidence
  return project.grade ? '已分析的类别里没有发现线索' : '分析完成后在这里给出结论'
})

const rankedProjects = computed(() => [...props.projects].sort((a, b) => gradeRank(a.grade) - gradeRank(b.grade)))
/** 右栏只放最重的五个；要点更多就去项目列表 */
const LIST_LIMIT = 5
const listedProjects = computed(() => rankedProjects.value.slice(0, LIST_LIMIT))
const restProjects = computed(() => Math.max(0, rankedProjects.value.length - listedProjects.value.length))
const hasTodo = computed(() => props.todo.some((item) => item.value > 0))

function openProject(id: string | null) {
  if (!id) return
  void router.push(`/projects/${id}/analysis`)
}

/** 列表行右侧的短时间：12-08 14:30 */
const shortTime = (iso: string | null): string => {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** 没有最硬证据时的一行小字：按等级说明，或等分析完成 */
const rowLine = (project: OverviewProject): string => {
  if (project.hardest_evidence) return project.hardest_evidence
  return project.grade ? GRADE_INFO[project.grade].brief : '还没有分析'
}
</script>

<template>
  <Panel title="分析台">
    <div class="grid grid-cols-1 gap-4 lg:grid-cols-12">
      <!-- 示波屏 -->
      <div class="min-w-0 lg:col-span-8">
        <RelationGraph
          v-if="displayed"
          :graph="graph"
          :top-inset="64"
          :reveal="effectiveReveal"
          :active="Boolean(runningForDisplayed)"
          enter
          :height="scopeHeight"
          @node="openProject(displayedId)"
          @edge="openProject(displayedId)"
        >
          <template #status>
            <div v-if="displayed" class="max-w-[540px]">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-sm leading-tight font-medium text-ink-text">{{ displayed.name }}</span>
                <span
                  class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium"
                  :style="{
                    color: chipColor,
                    borderColor: `color-mix(in srgb, ${chipColor} 45%, transparent)`,
                    backgroundColor: `color-mix(in srgb, ${chipColor} 12%, transparent)`,
                  }"
                >
                  <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                  {{ scopeGrade ?? '未分析' }}
                </span>
              </div>
              <p class="mt-1.5 max-w-[420px] truncate text-xs text-ink-text-dim">{{ hardestLine }}</p>
              <p v-if="runningForDisplayed" class="mt-1.5 flex items-center gap-2 text-xs text-signal">
                <AgentMark :size="16" thinking on-dark />
                分析中 · 第 {{ runningForDisplayed.step }} 步，共 {{ runningForDisplayed.step_count }} 步 · 已用 {{ elapsedOf(runningForDisplayed) }} 秒
              </p>
            </div>
          </template>
        </RelationGraph>
      </div>

      <!-- 右侧三块 -->
      <div ref="rightCol" class="flex min-h-0 min-w-0 flex-col lg:col-span-4">
        <!-- 进行中的分析 -->
        <div v-if="running.length" class="shrink-0 border-b border-border px-1 pt-1 pb-3">
          <h3 class="text-[13px] font-semibold text-foreground">进行中的分析</h3>
          <div v-for="run in running" :key="run.run_id" class="mt-3">
            <div class="flex items-baseline justify-between gap-2">
              <button
                type="button"
                class="min-w-0 truncate text-[13px] font-medium text-foreground transition-colors duration-150 hover:text-primary"
                :title="run.project_name"
                @click="openProject(run.project_id)"
              >
                {{ run.project_name }}
              </button>
              <span class="num shrink-0 text-xs text-muted-foreground">已用 {{ elapsedOf(run) }} 秒</span>
            </div>
            <p class="mt-0.5 truncate text-xs text-muted-foreground">{{ run.step_name }}</p>
            <!-- 七段进度：做完的藏青，正在做的信号青在跳 -->
            <div class="mt-2 flex gap-1" role="img" :aria-label="`第 ${run.step} 步，共 ${run.step_count} 步`">
              <span
                v-for="index in run.step_count"
                :key="index"
                class="h-1.5 flex-1 rounded-full"
                :class="index < run.step ? 'bg-primary' : index === run.step ? 'bg-signal animate-pulse' : 'bg-muted'"
              />
            </div>
          </div>
        </div>

        <!-- 需要处理 -->
        <div class="shrink-0 border-b border-border px-1 py-3">
          <h3 class="text-[13px] font-semibold text-foreground">需要处理</h3>
          <div v-if="hasTodo" class="mt-1 grid grid-cols-2 gap-2">
            <RouterLink
              v-for="item in todo"
              :key="item.key"
              :to="item.to"
              class="group rounded-sm px-2 py-1 transition-colors duration-150 hover:bg-muted"
              :title="item.label"
            >
              <span class="num block text-kpi font-semibold tracking-tight text-foreground transition-colors duration-150 group-hover:text-primary">
                <CountUp :value="item.value" />
              </span>
              <span class="mt-1 block text-xs text-muted-foreground">{{ item.label }}</span>
            </RouterLink>
          </div>
          <p v-else class="mt-2 text-[13px] text-muted-foreground">没有需要处理的事</p>
        </div>

        <!-- 项目风险 -->
        <div class="flex min-h-0 flex-1 flex-col py-3 pl-1">
          <div class="flex shrink-0 items-baseline justify-between gap-2 px-1 pb-1.5">
            <h3 class="text-[13px] font-semibold text-foreground">项目风险</h3>
            <span class="text-xs text-foreground-3">按等级从重到轻</span>
          </div>
          <ul class="list-none space-y-0.5 pr-1" data-risk-list>
            <li v-for="project in listedProjects" :key="project.id">
              <button
                type="button"
                class="w-full rounded-sm px-2 py-1 text-left transition-colors duration-150"
                :data-risk-item="project.id"
                :class="project.id === displayedId ? 'bg-primary-soft' : 'hover:bg-muted'"
                @mouseenter="hoverId = project.id"
                @mouseleave="hoverId = null"
                @focus="hoverId = project.id"
                @blur="hoverId = null"
                @click="openProject(project.id)"
              >
                <span class="flex items-center gap-2">
                  <span class="size-2 shrink-0 rounded-full" :style="{ background: gradeColorVar(project.grade) }" aria-hidden="true" />
                  <span class="min-w-0 flex-1 truncate text-[13px] font-medium text-foreground">{{ project.name }}</span>
                  <span v-if="project.status === 'running'" class="shrink-0 text-xs text-primary">分析中</span>
                  <span v-else class="num shrink-0 text-xs text-foreground-3">{{ shortTime(project.last_analysis_at) }}</span>
                </span>
                <span class="mt-0.5 block truncate pl-4 text-xs text-muted-foreground">
                  {{ rowLine(project) }}
                </span>
              </button>
            </li>
          </ul>
          <RouterLink
            v-if="restProjects"
            to="/projects"
            class="mt-1.5 shrink-0 px-2 text-xs text-primary transition-colors hover:text-primary/80"
          >
            另有 {{ restProjects }} 个项目，去项目列表看
          </RouterLink>
        </div>
      </div>
    </div>
  </Panel>
</template>
