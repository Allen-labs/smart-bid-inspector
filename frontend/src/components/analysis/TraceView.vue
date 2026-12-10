<script setup lang="ts">
/**
 * 全链路：一次分析的完整过程。材料 → 规则比对 → 企业关联 → 智能研判 → 知识检索 → 人工复核，
 * 每一环做了什么、产出了什么，全部来自这一次运行的留痕（GET /api/runs/{id}/trace），没有另写一套说明文字。
 *
 * 没发生的环节如实写“没有执行”：没有调用模型就是没有调用，不拿别的话填。
 */
import { useQuery } from '@tanstack/vue-query'
import { Check, CircleDashed, Minus, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'

import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { runsApi } from '@/lib/api/inspection'
import { formatTime, modeText } from '@/lib/format'
import type { TraceLink, TraceStatus } from '@/lib/types/trace'

const props = defineProps<{ projectId: string; runId: string }>()
const emit = defineEmits<{ clue: [clueId: string] }>()

const trace = useQuery({
  queryKey: computed(() => ['trace', props.runId]),
  queryFn: () => runsApi.trace(props.runId),
})

const data = computed(() => trace.data.value ?? null)

/* ---------------- 状态与时间的写法 ---------------- */

const STATUS_LABEL: Record<string, string> = {
  done: '已完成',
  partial: '部分完成',
  skipped: '未执行',
  failed: '未完成',
  pending: '待处理',
  running: '进行中',
  queued: '排队中',
  ok: '成功',
  error: '失败',
}
const statusText = (status: TraceStatus | string | null | undefined) => (status ? (STATUS_LABEL[status] ?? status) : '—')

type Tone = 'ok' | 'warn' | 'bad' | 'off'
const toneOf = (status: TraceStatus | string | null | undefined): Tone => {
  if (status === 'done' || status === 'ok' || status === 'succeeded') return 'ok'
  if (status === 'partial' || status === 'running' || status === 'queued') return 'warn'
  if (status === 'failed' || status === 'error') return 'bad'
  return 'off'
}
const DOT: Record<Tone, string> = {
  ok: 'bg-emerald-500',
  warn: 'bg-amber-500',
  bad: 'bg-red-500',
  off: 'bg-muted-foreground/35',
}
const LINK_SECTION: Record<TraceLink['key'], string> = {
  materials: 'trace-materials',
  rules: 'trace-steps',
  entities: 'trace-steps',
  model: 'trace-model',
  retrieval: 'trace-retrieval',
  review: 'trace-clues',
}

const pad = (value: number) => String(value).padStart(2, '0')
/** 21:47:41 */
function clock(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}
/** 270 毫秒、1.6 秒 */
function millis(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—'
  return ms < 1000 ? `${ms} 毫秒` : `${(ms / 1000).toFixed(1)} 秒`
}

/** 模型给的态度 → 界面的说法：支持 / 推翻 / 存疑 */
const OPINION: Record<string, { text: string; tone: string }> = {
  支持: { text: '支持', tone: 'text-grade-ok' },
  削弱: { text: '推翻', tone: 'text-grade-high' },
  不足以判断: { text: '存疑', tone: 'text-grade-suspect' },
}
const opinionOf = (stance: string | null) =>
  stance ? (OPINION[stance] ?? { text: stance, tone: 'text-grade-suspect' }) : null
const REVIEW: Record<string, string> = { pending: '待复核', accepted: '已采纳', rejected: '已驳回', regraded: '已改判' }

/* ---------------- 各区块的数据 ---------------- */

const maxDuration = computed(() => Math.max(1, ...(data.value?.steps ?? []).map((step) => step.duration_ms ?? 0)))

/** 模型逐条研判、项目级智能研判的明细：只取能一行说清的项，调用明细另有表格 */
const rowsOf = (detail: Record<string, unknown> | null | undefined) =>
  Object.entries(detail ?? {})
    .filter(([key, value]) => key !== '调用明细' && value !== null && value !== undefined && value !== '')
    .map(([key, value]) => [key, Array.isArray(value) ? `${value.length} 项` : typeof value === 'object' ? `${Object.keys(value as object).length} 项` : String(value)] as const)

const judgeRows = computed(() => rowsOf(data.value?.model.judge?.detail))
const synthesisRows = computed(() => rowsOf(data.value?.model.synthesis?.detail))

const disabledRules = computed(() => data.value?.rule_state.disabled ?? [])
const restrengthRules = computed(() => data.value?.rule_state.strength ?? [])
const reviews = computed(() => data.value?.reviews ?? { total: 0, accept: 0, reject: 0, regrade: 0 })

function jump(key: TraceLink['key']) {
  document.getElementById(LINK_SECTION[key])?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
</script>

<template>
  <div class="flex flex-col gap-4" data-trace-view>
    <ErrorNotice v-if="trace.error.value" :error="trace.error.value" @retry="trace.refetch()" />

    <div v-else-if="trace.isPending.value" class="panel p-5">
      <Skeleton class="h-6 w-72" />
      <div class="mt-4 grid grid-cols-6 gap-3">
        <Skeleton v-for="index in 6" :key="index" class="h-16" />
      </div>
      <Skeleton v-for="index in 4" :key="`row-${index}`" class="mt-3 h-10" />
    </div>

    <template v-else-if="data">
      <!-- 概况 -->
      <header class="flex flex-wrap items-center justify-between gap-x-8 gap-y-3">
        <div class="min-w-0">
          <p class="text-[13px] leading-6 text-muted-foreground">
            {{ data.stage === 'pre' ? '招标文件体检' : '投标文件分析' }}
            <span class="mx-2 text-foreground-3" aria-hidden="true">·</span>
            {{ formatTime(data.started_at, true) }}
            <span class="mx-2 text-foreground-3" aria-hidden="true">·</span>
            {{ modeText(data.mode) }}
            <template v-if="data.model?.synthesis?.detail?.['模型']">
              <span class="mx-2 text-foreground-3" aria-hidden="true">·</span>
              {{ data.model.synthesis.detail['模型'] }}
            </template>
          </p>
          <p v-if="data.rating" class="mt-1 flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
            结论
            <GradeBadge :grade="data.rating" />
            <span class="text-foreground">{{ data.rating_reason }}</span>
          </p>
        </div>
        <p v-if="data.mode_reason" class="max-w-xl text-right text-xs leading-5 text-muted-foreground">{{ data.mode_reason }}</p>
      </header>

      <!-- 六个环节 -->
      <nav class="panel grid grid-cols-2 gap-px overflow-hidden p-0 md:grid-cols-3 xl:grid-cols-6" aria-label="全链路环节">
        <button
          v-for="link in data.links"
          :key="link.key"
          type="button"
          class="flex flex-col gap-2 bg-card px-4 py-3.5 text-left transition-colors duration-150 hover:bg-muted/50"
          @click="jump(link.key)"
        >
          <span class="flex items-center justify-between gap-2">
            <span class="flex items-center gap-2 text-[13px] font-medium text-foreground">
              <span class="size-2 shrink-0 rounded-full" :class="DOT[toneOf(link.status)]" aria-hidden="true" />
              {{ link.name }}
            </span>
            <span v-if="link.count" class="num text-xs text-muted-foreground">{{ link.count }}</span>
          </span>
          <span class="line-clamp-2 text-xs leading-5 text-muted-foreground">{{ link.summary }}</span>
        </button>
      </nav>

      <div v-if="disabledRules.length || restrengthRules.length" class="rounded-sm border border-dashed border-line-strong bg-card px-4 py-3 text-[13px] leading-6 text-muted-foreground">
        规则库在本次分析中的调整：
        <span v-if="disabledRules.length">停用了 {{ disabledRules.length }} 条（{{ disabledRules.map((item) => item.name).join('、') }}），不出这类线索</span>
        <span v-if="disabledRules.length && restrengthRules.length">；</span>
        <span v-if="restrengthRules.length">{{ restrengthRules.map((item) => `${item.name}按${item.strength === 'strong' ? '强证据' : '弱信号'}计`).join('、') }}</span>
      </div>

      <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
        <div class="flex min-w-0 flex-col gap-4 xl:col-span-7">
          <!-- 材料 -->
          <section id="trace-materials" class="panel scroll-mt-20">
            <h2 class="text-[15px] font-semibold tracking-[0.01em] text-foreground">材料与解析</h2>
            <p class="mt-1 text-xs text-muted-foreground">解析成功的材料才参与后面的比对；平台导出表由各自的读取器直接读，不走统一解析。</p>
            <!-- 材料表：左栏只有六七百像素，三列就够；页数并在状态后面，不再单占一列被裁掉 -->
            <div class="mt-3 overflow-x-auto">
              <table class="w-full min-w-[420px] text-[13px]">
                <thead>
                  <tr class="border-b border-border text-left text-xs text-muted-foreground">
                    <th class="pb-2 pr-3 font-medium">材料</th>
                    <th class="w-[88px] pb-2 pr-3 font-medium">角色</th>
                    <th class="w-[132px] pb-2 text-right font-medium">解析与页数</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in data.materials" :key="item.id" class="border-b border-border/60 last:border-0">
                    <td class="max-w-0 truncate py-2 pr-3 text-foreground" :title="item.file_name">{{ item.file_name }}</td>
                    <td class="py-2 pr-3 whitespace-nowrap text-muted-foreground">{{ item.role_name }}</td>
                    <td class="py-2 text-right whitespace-nowrap">
                      <span class="inline-flex items-center gap-1.5" :class="item.parse_status === 'parsed' || item.role === 'platform' ? 'text-foreground' : 'text-grade-high'">
                        <span class="size-1.5 rounded-full" :class="item.parse_status === 'parsed' || item.role === 'platform' ? 'bg-emerald-500' : 'bg-red-500'" aria-hidden="true" />
                        {{ item.role === 'platform' ? '直接读取' : item.parse_status === 'parsed' ? '解析成功' : '解析失败' }}
                      </span>
                      <span v-if="item.page_count" class="num ml-2 text-xs text-muted-foreground">{{ item.page_count }} 页</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          <!-- 步骤 -->
          <section id="trace-steps" class="panel scroll-mt-20">
            <h2 class="text-[15px] font-semibold tracking-[0.01em] text-foreground">分析步骤</h2>
            <p class="mt-1 text-xs text-muted-foreground">每一步做了什么、用了多久。条越长，这一步花的时间越多。</p>
            <ol class="mt-4 flex flex-col gap-2.5">
              <li v-for="step in data.steps" :key="step.seq" class="grid grid-cols-[28px_minmax(0,1fr)_88px] items-start gap-x-3 gap-y-1">
                <span class="num mt-0.5 text-xs text-muted-foreground">{{ String(step.seq).padStart(2, '0') }}</span>
                <div class="min-w-0">
                  <p class="flex flex-wrap items-center gap-2 text-[13px] font-medium text-foreground">
                    <span class="size-1.5 rounded-full" :class="DOT[toneOf(step.status)]" aria-hidden="true" />
                    {{ step.name }}
                    <span class="text-xs font-normal text-muted-foreground">{{ statusText(step.status) }}</span>
                  </p>
                  <div class="mt-1.5 h-1 overflow-hidden rounded-full bg-muted">
                    <div
                      class="h-full rounded-full transition-[width] duration-500"
                      :class="toneOf(step.status) === 'bad' ? 'bg-red-400' : 'bg-primary/70'"
                      :style="{ width: `${Math.max(3, Math.round(((step.duration_ms ?? 0) / maxDuration) * 100))}%` }"
                    />
                  </div>
                  <p v-if="step.summary" class="mt-1.5 text-xs leading-5 text-muted-foreground">{{ step.summary }}</p>
                </div>
                <span class="num mt-0.5 text-right text-xs text-muted-foreground">{{ millis(step.duration_ms) }}</span>
              </li>
            </ol>
          </section>

          <!-- 智能研判 -->
          <section id="trace-model" class="panel scroll-mt-20">
            <h2 class="text-[15px] font-semibold tracking-[0.01em] text-foreground">智能研判</h2>
            <p class="mt-1 text-xs text-muted-foreground">模型对每条线索给意见，再把线索讲成项目级的结论。这里记的是每一次调用的摘要，不记原文全文与报文。</p>

            <div v-if="data.model?.calls.length" class="mt-4 flex flex-col gap-6">
              <div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div>
                  <p class="flex items-center gap-2 text-[13px] font-medium text-foreground">
                    <span class="size-1.5 rounded-full" :class="DOT[toneOf(data.model.judge?.status)]" aria-hidden="true" />
                    逐条给意见
                    <span class="text-xs font-normal text-muted-foreground">{{ statusText(data.model.judge?.status) }}</span>
                  </p>
                  <dl class="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs leading-5">
                    <template v-for="[key, value] in judgeRows" :key="key">
                      <dt class="text-muted-foreground">{{ key }}</dt>
                      <dd class="text-foreground">{{ value }}</dd>
                    </template>
                  </dl>
                </div>
                <div>
                  <p class="flex items-center gap-2 text-[13px] font-medium text-foreground">
                    <span class="size-1.5 rounded-full" :class="DOT[toneOf(data.model.synthesis?.status)]" aria-hidden="true" />
                    项目级研判
                    <span class="text-xs font-normal text-muted-foreground">{{ statusText(data.model.synthesis?.status) }}</span>
                  </p>
                  <dl class="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-xs leading-5">
                    <template v-for="[key, value] in synthesisRows" :key="key">
                      <dt class="text-muted-foreground">{{ key }}</dt>
                      <dd class="text-foreground">{{ value }}</dd>
                    </template>
                  </dl>
                </div>
              </div>

              <p v-if="data.model.paused" class="flex items-center gap-2 text-xs text-grade-suspect">
                <TriangleAlert :size="14" :stroke-width="1.75" aria-hidden="true" />
                有 {{ data.model.paused }} 次调用因模型连续失败被暂停，相应的线索只出了规则结论。
              </p>

              <table class="w-full text-xs">
                <thead>
                  <tr class="border-b border-border text-left text-muted-foreground">
                    <th class="pb-2 font-medium">时间</th>
                    <th class="pb-2 font-medium">所在步骤</th>
                    <th class="pb-2 font-medium">摘要</th>
                    <th class="pb-2 pr-4 text-right font-medium">耗时</th>
                    <th class="pb-2 font-medium">结果</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(call, index) in data.model.calls" :key="index" class="border-b border-border/60 last:border-0">
                    <td class="num py-2 pr-3 text-muted-foreground">{{ clock(call.at) }}</td>
                    <td class="py-2 pr-3 text-muted-foreground">{{ call.step ?? '—' }}</td>
                    <td class="max-w-[360px] py-2 pr-3 text-foreground">{{ call.summary ?? call.title ?? '—' }}</td>
                    <td class="num py-2 pr-3 text-right text-muted-foreground">{{ millis(call.duration_ms) }}</td>
                    <td class="py-2">
                      <span class="inline-flex items-center gap-1.5" :class="toneOf(call.status) === 'ok' ? 'text-foreground' : 'text-grade-high'">
                        <span class="size-1.5 rounded-full" :class="DOT[toneOf(call.status)]" aria-hidden="true" />
                        {{ call.status === 'skipped' ? '已暂停' : statusText(call.status) }}
                      </span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-else class="mt-4 flex items-center gap-2 text-[13px] leading-6 text-muted-foreground">
              <CircleDashed :size="16" :stroke-width="1.75" class="shrink-0" aria-hidden="true" />
              本次未调用模型{{ data.mode_reason ? `：${data.mode_reason}` : '，线索仅经过规则比对' }}。
            </p>
          </section>

          <!-- 知识检索 -->
          <section id="trace-retrieval" class="panel scroll-mt-20">
            <h2 class="text-[15px] font-semibold tracking-[0.01em] text-foreground">知识检索</h2>
            <p class="mt-1 text-xs text-muted-foreground">模型给意见时，从知识库里查过哪些法规、规则与条款上下文。</p>
            <table v-if="data.retrieval.length" class="mt-4 w-full text-xs">
              <thead>
                <tr class="border-b border-border text-left text-muted-foreground">
                  <th class="pb-2 font-medium">所在步骤</th>
                  <th class="pb-2 font-medium">检索了什么</th>
                  <th class="pb-2 pr-4 text-right font-medium">耗时</th>
                  <th class="pb-2 font-medium">结果</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, index) in data.retrieval" :key="index" class="border-b border-border/60 last:border-0">
                  <td class="py-2 pr-3 text-muted-foreground">{{ row.step ?? '—' }}</td>
                  <td class="max-w-[420px] py-2 pr-3 text-foreground">
                    <span v-if="row.title" class="font-medium">{{ row.title }}</span>
                    <span v-if="row.summary" class="text-muted-foreground">{{ row.title ? '：' : '' }}{{ row.summary }}</span>
                  </td>
                  <td class="num py-2 pr-3 text-right text-muted-foreground">{{ millis(row.duration_ms) }}</td>
                  <td class="py-2">{{ statusText(row.status) }}</td>
                </tr>
              </tbody>
            </table>
            <p v-else class="mt-4 flex items-center gap-2 text-[13px] leading-6 text-muted-foreground">
              <CircleDashed :size="16" :stroke-width="1.75" class="shrink-0" aria-hidden="true" />
              模型没有调用知识库。
            </p>
          </section>
        </div>

        <div class="flex min-w-0 flex-col gap-4 xl:col-span-5">
          <!-- 线索与复核 -->
          <section id="trace-clues" class="panel scroll-mt-20">
            <h2 class="text-[15px] font-semibold tracking-[0.01em] text-foreground">线索与人工复核</h2>
            <p class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>共 {{ data.clues.length }} 条线索</span>
              <span class="inline-flex items-center gap-1"><Check :size="13" :stroke-width="2" class="text-grade-ok" aria-hidden="true" />已采纳 {{ reviews.accept }}</span>
              <span class="inline-flex items-center gap-1"><Minus :size="13" :stroke-width="2" class="text-grade-high" aria-hidden="true" />已驳回 {{ reviews.reject }}</span>
              <span>已改判 {{ reviews.regrade }}</span>
            </p>
            <ul class="mt-4 flex flex-col gap-2">
              <li v-for="clue in data.clues" :key="clue.id">
                <button
                  type="button"
                  class="flex w-full items-start gap-3 rounded-sm border border-transparent px-2 py-2 text-left transition-colors duration-150 hover:border-border hover:bg-muted/40"
                  @click="emit('clue', clue.id)"
                >
                  <span class="num mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold" :class="clue.n ? 'bg-gold-soft text-gold-strong ring-1 ring-gold-border' : 'bg-muted text-muted-foreground'">
                    {{ clue.n ?? '·' }}
                  </span>
                  <span class="min-w-0 flex-1">
                    <span class="block text-[13px] leading-[1.6] text-foreground">{{ clue.title }}</span>
                    <span class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                      <GradeBadge :grade="clue.grade" />
                      <span v-if="opinionOf(clue.model_grade)" class="font-medium" :class="opinionOf(clue.model_grade)?.tone">模型意见 {{ opinionOf(clue.model_grade)?.text }}</span>
                      <span v-else>没有送模型</span>
                      <span>{{ clue.fusion_decision || '' }}</span>
                      <span class="ml-auto">{{ REVIEW[clue.review_status] ?? clue.review_status }}</span>
                    </span>
                  </span>
                </button>
              </li>
              <li v-if="!data.clues.length" class="text-[13px] leading-6 text-muted-foreground">本次分析未产出线索。</li>
            </ul>
            <p class="mt-3 text-xs leading-5 text-muted-foreground">带金色序号的，是项目级智能研判的推理里引用到的线索。</p>
          </section>

          <!-- 已查范围 -->
          <section v-if="data.coverage.length" class="panel">
            <h2 class="text-[15px] font-semibold tracking-[0.01em] text-foreground">已查范围</h2>
            <ul class="mt-3 flex flex-col gap-1.5 text-[13px] leading-6">
              <li v-for="row in data.coverage" :key="String(row.category)" class="flex items-start justify-between gap-4">
                <span class="min-w-0 text-foreground">
                  {{ row.name }}
                  <span v-if="row.status !== '已核'" class="ml-2 text-xs text-muted-foreground">{{ row.missing }}</span>
                </span>
                <span class="shrink-0 text-xs" :class="row.status === '已核' ? 'text-muted-foreground' : 'text-grade-suspect'">
                  {{ row.status === '已核' ? `${row.findings ?? 0} 条线索` : '未分析' }}
                </span>
              </li>
            </ul>
          </section>
        </div>
      </div>
    </template>
  </div>
</template>
