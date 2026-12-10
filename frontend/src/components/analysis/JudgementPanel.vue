<script setup lang="ts">
/**
 * 智能研判：分析页的第一屏。左边是引擎按判定表评出的项目风险等级，右边是智能体把线索讲成的一句话结论；
 * 下面三栏是它的推理（每条都挂着依据的线索编号）、每一组投标人的推理链、下一步核实什么、建议去网上查什么。
 *
 * 三种状态都如实呈现：有结论；没有线索所以不需要研判；模型没接通或没答上来（写明原因，不装作研判过）。
 * 推理里引用的线索编号对不上任何一条线索时，只当普通文字，不给它可点的样子。
 */
import { CircleAlert, CornerDownRight, Globe, MessageCircleQuestion, Sparkles } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import BrandMark from '@/components/brand/BrandMark.vue'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import GradeRing from '@/components/viz/GradeRing.vue'
import { isWebSearchUnavailable, useWebSearch } from '@/composables/useWebSearch'
import type { Clue, ProjectJudgement, RiskGrade } from '@/lib/types/analysis'
import type { WebSearchHit } from '@/lib/types/websearch'

const props = defineProps<{
  projectId: string
  synthesis: ProjectJudgement | null | undefined
  grade: RiskGrade
  /** 引擎给出的评级理由 */
  ratingReason: string
  /** 没有智能研判时顶上的一句话 */
  fallback: string
  /** 这一次分析的全部线索，用来把研判里的线索编号对回去 */
  clues: Clue[]
}>()
const emit = defineEmits<{ clue: [clueId: string]; trace: [] }>()

const router = useRouter()
const REF = /\[(\d{1,3})\]/g

/* ---------------- 研判里的线索编号 → 线索 ---------------- */

const clueByNumber = computed(() => {
  const map = new Map<number, Clue>()
  for (const row of props.synthesis?.clueIndex ?? []) {
    const exact = props.clues.find(
      (clue) =>
        clue.rule_id === row.rule_id &&
        clue.title === row.title &&
        row.parties.every((name) => clue.evidence.some((item) => item.bidder_name === name)),
    )
    const found = exact ?? props.clues.find((clue) => clue.rule_id === row.rule_id && clue.title === row.title)
    if (found) map.set(row.n, found)
  }
  return map
})

type Segment = { kind: 'text'; text: string } | { kind: 'ref'; n: number }

/** 把一条推理拆成文字与线索编号：正文里写了 [1][2] 就地变成编号；一个都没写时，把它登记的依据缀在句尾 */
/** 一段文字里的 [1][2] 就地拆成线索编号 */
const splitRefs = (text: string): Segment[] => {
  const out: Segment[] = []
  let last = 0
  for (const match of text.matchAll(REF)) {
    const at = match.index ?? 0
    if (at > last) out.push({ kind: 'text', text: text.slice(last, at) })
    out.push({ kind: 'ref', n: Number(match[1]) })
    last = at + match[0].length
  }
  if (last < text.length) out.push({ kind: 'text', text: text.slice(last) })
  return out
}

const segmentsOf = (point: ProjectJudgement['points'][number]): Segment[] => {
  const out = splitRefs(point.text)
  if (!out.some((item) => item.kind === 'ref')) {
    for (const n of point.clues) out.push({ kind: 'ref', n })
  }
  return out
}

const state = computed<'ready' | 'clean' | 'missing' | 'none'>(() => {
  if (!props.synthesis) return 'none'
  if (props.synthesis.available) return 'ready'
  return props.synthesis.reason.includes('没有线索') ? 'clean' : 'missing'
})
const headline = computed(() => (state.value === 'ready' ? props.synthesis?.headline ?? '' : props.fallback))
const seconds = computed(() => {
  const ms = props.synthesis?.latency_ms ?? 0
  return ms ? `${(ms / 1000).toFixed(1)} 秒` : ''
})

/* ---------------- 全网检索 ---------------- */

const webSearch = useWebSearch()
const hits = ref<WebSearchHit[] | null>(null)
const searchNote = ref('')
const searching = ref<number | null>(null)

async function runSearch(index: number, query: string) {
  if (searching.value !== null) return
  searching.value = index
  searchNote.value = ''
  try {
    const reply = await webSearch.mutateAsync({ query, project_id: props.projectId })
    hits.value = reply.ok ? reply.hits.slice(0, 4) : null
    if (!reply.ok) searchNote.value = reply.error || '这一次没有检索到网页'
  } catch (error) {
    hits.value = null
    searchNote.value = isWebSearchUnavailable(error)
      ? '全网检索现在不可用：还没有接入检索源。到检索平台接入后，可以在这里直接查。'
      : '没有检索成功，请稍后再试'
  } finally {
    searching.value = null
  }
}

function ask(question: string) {
  void router.push({ path: '/agent', query: { project: props.projectId, q: question } })
}
</script>

<template>
  <section class="judgement relative overflow-hidden rounded-md border border-border bg-card shadow-card" data-judgement-panel>
    <!-- 顶上一道慧眼金细线：这一块是智能体的产出 -->
    <span class="gold-thread" aria-hidden="true" />

    <header class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 pt-4 pb-3 sm:px-6">
      <div class="flex min-w-0 items-center gap-3">
        <BrandMark :size="32" compact :animate="state === 'ready' ? 'working' : 'never'" />
        <div class="min-w-0">
          <h2 class="text-[15px] leading-[1.35] font-semibold tracking-[0.01em] text-foreground">智能研判</h2>
          <p class="mt-0.5 text-xs leading-5 text-muted-foreground">智能体把线索讲成结论，每一条推理都标注了依据的线索；找不到依据的推理不采用</p>
        </div>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <template v-if="state === 'ready'">
          <span v-if="synthesis?.model" class="meta">模型 {{ synthesis.model }}<template v-if="seconds"> · {{ seconds }}</template></span>
          <span class="meta">{{ synthesis?.points.length ?? 0 }} 条推理均标注依据</span>
          <span v-if="synthesis?.dropped" class="meta">另有 {{ synthesis.dropped }} 条没有依据，未采用</span>
        </template>
        <Button variant="ghost" size="xs" class="text-muted-foreground" @click="emit('trace')">
          <CornerDownRight :size="13" :stroke-width="1.75" aria-hidden="true" />
          这个结论怎么来的
        </Button>
        <Button
          variant="outline"
          size="xs"
          class="border-gold-border text-gold-strong hover:bg-gold-soft hover:text-gold-strong"
          @click="ask(`这个项目的风险等级为什么是${grade}？哪几条线索最硬，下一步先核实什么？`)"
        >
          <MessageCircleQuestion :size="13" :stroke-width="1.75" aria-hidden="true" />
          问问智能体
        </Button>
      </div>
    </header>

    <!-- 结论：左边是等级，右边是一句话与它的依据 -->
    <div class="flex flex-col gap-x-8 gap-y-4 px-5 sm:flex-row sm:items-center sm:px-6 xl:pr-8">
      <GradeRing :grade="grade" :size="124" caption="项目风险等级" class="mx-auto shrink-0 sm:mx-0" />
      <div class="min-w-0 flex-1">
        <p class="text-pretty text-[20px] leading-[1.55] font-semibold tracking-[-0.01em] text-foreground">{{ headline }}</p>
        <p class="mt-2 text-[13px] leading-6 text-muted-foreground">
          <span class="font-medium text-foreground">风险等级怎么定的：</span>{{ ratingReason || '按判定表综合主体关联、行为线索与证据强度评定。' }}
        </p>
      </div>
    </div>

    <!-- 有结论：推理、分组、下一步 -->
    <div v-if="state === 'ready'" class="grid grid-cols-1 gap-x-8 gap-y-6 px-5 pt-5 pb-5 sm:px-6 xl:grid-cols-12">
      <div class="min-w-0 xl:col-span-5">
        <h3 class="section-title">推理与依据</h3>
        <ol class="mt-3 flex flex-col gap-3">
          <li v-for="(point, index) in synthesis?.points ?? []" :key="index" class="flex gap-3">
            <span class="num mt-0.5 w-5 shrink-0 text-[12px] font-medium text-gold-strong">{{ index + 1 }}</span>
            <p class="text-[13.5px] leading-[1.75] text-foreground">
              <template v-for="(part, partIndex) in segmentsOf(point)" :key="partIndex">
                <template v-if="part.kind === 'text'">{{ part.text }}</template>
                <Tooltip v-else-if="clueByNumber.has(part.n)">
                  <TooltipTrigger as-child>
                    <button
                      type="button"
                      class="ref"
                      :aria-label="`查看第 ${part.n} 条线索`"
                      @click="emit('clue', clueByNumber.get(part.n)?.id ?? '')"
                    >
                      {{ part.n }}
                    </button>
                  </TooltipTrigger>
                  <TooltipContent class="max-w-80 whitespace-normal leading-relaxed">
                    <span class="font-medium">第 {{ part.n }} 条线索：</span>{{ clueByNumber.get(part.n)?.title }}
                  </TooltipContent>
                </Tooltip>
                <span v-else class="text-muted-foreground">[{{ part.n }}]</span>
              </template>
            </p>
          </li>
        </ol>
      </div>

      <div class="min-w-0 xl:col-span-4">
        <h3 class="section-title">每一组投标人身上，线索怎么连起来</h3>
        <ul class="mt-3 flex flex-col gap-3">
          <li v-for="(group, index) in synthesis?.groups ?? []" :key="index" class="rounded-sm bg-muted/50 p-3">
            <p class="text-[13px] font-medium leading-6 text-foreground">{{ group.parties.join(' · ') }}</p>
            <p class="mt-1 text-[13px] leading-[1.75] text-foreground">
              <template v-for="(part, partIndex) in splitRefs(group.chain)" :key="partIndex">
                <template v-if="part.kind === 'text'">{{ part.text }}</template>
                <Tooltip v-else-if="clueByNumber.has(part.n)">
                  <TooltipTrigger as-child>
                    <button type="button" class="ref" :aria-label="`查看第 ${part.n} 条线索`" @click="emit('clue', clueByNumber.get(part.n)?.id ?? '')">
                      {{ part.n }}
                    </button>
                  </TooltipTrigger>
                  <TooltipContent class="max-w-80 whitespace-normal leading-relaxed">
                    <span class="font-medium">第 {{ part.n }} 条线索：</span>{{ clueByNumber.get(part.n)?.title }}
                  </TooltipContent>
                </Tooltip>
                <span v-else class="text-muted-foreground">[{{ part.n }}]</span>
              </template>
            </p>
            <p v-if="group.next" class="mt-1.5 text-xs leading-5 text-muted-foreground">先核实：{{ group.next }}</p>
          </li>
          <li v-if="!(synthesis?.groups ?? []).length" class="text-[13px] leading-6 text-muted-foreground">这一次的线索没有落在同一组投标人身上，没有成组的推理链。</li>
        </ul>
      </div>

      <div class="min-w-0 xl:col-span-3">
        <h3 class="section-title">下一步核实什么</h3>
        <ol class="mt-3 flex flex-col gap-2">
          <li v-for="(step, index) in synthesis?.next_steps ?? []" :key="index" class="flex gap-2.5 text-[13px] leading-[1.7] text-foreground">
            <span class="num mt-0.5 flex size-4.5 shrink-0 items-center justify-center rounded-full bg-primary-soft text-[11px] font-medium text-primary">{{ index + 1 }}</span>
            <span class="text-pretty">{{ step }}</span>
          </li>
        </ol>

        <template v-if="synthesis?.search_suggestions.length">
          <h3 class="section-title mt-5 flex items-center gap-1.5">
            <Globe :size="14" :stroke-width="1.75" class="text-gold-strong" aria-hidden="true" />
            建议去网上查
          </h3>
          <ul class="mt-3 flex flex-col gap-2.5">
            <li v-for="(item, index) in synthesis?.search_suggestions ?? []" :key="index" class="text-[13px] leading-[1.7]">
              <p class="text-foreground">
                <span v-if="item.target" class="font-medium">{{ item.target }}</span>
                <span v-if="item.why" class="text-muted-foreground">：{{ item.why }}</span>
              </p>
              <div class="mt-1 flex flex-wrap items-center gap-2">
                <code class="max-w-full truncate rounded-xs bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">{{ item.query }}</code>
                <Button variant="outline" size="xs" :disabled="searching !== null" @click="runSearch(index, item.query)">
                  {{ searching === index ? '检索中…' : '全网检索' }}
                </Button>
              </div>
            </li>
          </ul>
          <div v-if="hits?.length" class="mt-3 flex flex-col gap-2 border-l-2 border-gold-border pl-3">
            <p class="text-xs text-muted-foreground">检索到的网页只是线索，要打开原文核对后才算依据。</p>
            <a v-for="hit in hits" :key="hit.url" :href="hit.url" target="_blank" rel="noopener noreferrer" class="group block">
              <p class="text-[13px] font-medium leading-5 text-foreground group-hover:text-primary group-hover:underline">{{ hit.title }}</p>
              <p class="mt-0.5 line-clamp-2 text-xs leading-5 text-muted-foreground">{{ hit.snippet }}</p>
              <p v-if="hit.site" class="mt-0.5 text-xs text-muted-foreground">{{ hit.site }}</p>
            </a>
          </div>
          <p v-if="searchNote" class="mt-3 rounded-sm bg-muted/60 px-3 py-2 text-xs leading-5 text-muted-foreground">{{ searchNote }}</p>
        </template>
      </div>
    </div>

    <!-- 没有线索：把已查范围写清楚 -->
    <div v-else-if="state === 'clean'" class="px-5 pt-5 pb-5 sm:px-6">
      <div class="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div class="min-w-0 xl:col-span-7">
          <h3 class="section-title">查了什么</h3>
          <ul class="mt-3 flex flex-col gap-2">
            <li v-for="(point, index) in synthesis?.points ?? []" :key="index" class="text-[13.5px] leading-[1.75] text-foreground">{{ point.text }}</li>
          </ul>
        </div>
        <div class="min-w-0 xl:col-span-5">
          <h3 class="section-title">还没有查到的</h3>
          <ul class="mt-3 flex flex-col gap-2">
            <li v-for="(step, index) in synthesis?.next_steps ?? []" :key="index" class="flex gap-2.5 text-[13px] leading-[1.7] text-muted-foreground">
              <span class="mt-2 size-1 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
              <span>{{ step }}</span>
            </li>
          </ul>
        </div>
      </div>
      <p class="mt-4 text-xs leading-5 text-muted-foreground">已查范围内没有线索，所以这一次没有做项目级智能研判。“没有线索”只说明这些材料里没有命中，不等于项目没有问题。</p>
    </div>

    <!-- 模型没接通或没答上来：如实说明 -->
    <div v-else-if="state === 'missing'" class="mx-5 mb-5 mt-5 flex flex-col gap-3 rounded-sm border border-dashed border-line-strong px-4 py-3.5 sm:mx-6 sm:flex-row sm:items-start">
      <CircleAlert :size="18" :stroke-width="1.75" class="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
      <div class="min-w-0 flex-1">
        <p class="text-sm font-medium leading-6 text-foreground">这一次没有项目级智能研判</p>
        <p class="mt-1 text-[13px] leading-6 text-muted-foreground">{{ synthesis?.reason }}</p>
        <ul v-if="synthesis?.next_steps.length" class="mt-2 flex flex-col gap-1.5">
          <li v-for="(step, index) in synthesis.next_steps" :key="index" class="text-xs leading-5 text-muted-foreground">{{ step }}</li>
        </ul>
      </div>
      <Button variant="outline" size="sm" as-child>
        <RouterLink to="/agent?section=models">模型服务</RouterLink>
      </Button>
    </div>

    <!-- 这一次分析早于这个功能 -->
    <div v-else class="mx-5 mb-5 mt-5 flex flex-col gap-3 rounded-sm border border-dashed border-line-strong px-4 py-3.5 sm:mx-6 sm:flex-row sm:items-center">
      <Sparkles :size="18" :stroke-width="1.75" class="shrink-0 text-gold" aria-hidden="true" />
      <p class="min-w-0 flex-1 text-[13px] leading-6 text-muted-foreground">这一次分析没有留下项目级智能研判。重新分析一次，智能体会把线索讲成结论，并给每条推理标上依据。</p>
      <Button variant="outline" size="sm" @click="ask(`帮我重新梳理这个项目：${fallback}`)">问问智能体</Button>
    </div>
  </section>
</template>

<style scoped>
.judgement {
  box-shadow: 0 1px 2px rgb(18 34 74 / 0.04), 0 8px 24px -18px rgb(138 90 12 / 0.35);
}
/* 顶上的慧眼金细线：从两侧淡入，中间最亮 */
.gold-thread {
  position: absolute;
  inset-inline: 0;
  top: 0;
  height: 2px;
  background: linear-gradient(90deg, transparent, var(--gold-bright) 16%, var(--gold) 50%, var(--gold-bright) 84%, transparent);
  opacity: 0.9;
}
.meta {
  border-radius: var(--radius-sm);
  border: 1px solid var(--gold-border);
  background: var(--gold-soft);
  padding: 2px 8px;
  font-size: 12px;
  line-height: 18px;
  color: var(--gold-strong);
}
.section-title {
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.08em;
  line-height: 18px;
  color: var(--muted-foreground);
}
/* 依据的线索编号：慧眼金的小方片，点了跳到那条线索 */
.ref {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 18px;
  margin: 0 1px;
  padding: 0 5px;
  border: 1px solid var(--gold-border);
  border-radius: 5px;
  background: var(--gold-soft);
  color: var(--gold-strong);
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1;
  vertical-align: 1px;
  transition:
    background-color 150ms,
    border-color 150ms;
}
.ref:hover {
  border-color: var(--gold);
  background: var(--gold-border);
}
</style>
