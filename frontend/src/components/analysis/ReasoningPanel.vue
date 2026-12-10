<script setup lang="ts">
/**
 * 智能研判：智能体把线索讲成结论的推理过程，分页呈现——推理要点、关联推理（标中）、下一步核实、建议检索。
 * 每条推理都挂着依据的线索编号，点编号回到那条线索；引用不到线索的推理后端已丢弃，这里如实写明丢弃条数。
 * 没有线索时不编推理，写明查了什么；模型没有参与时写明原因。
 */
import { CircleAlert, Sparkles } from '@lucide/vue'
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import BrandMark from '@/components/brand/BrandMark.vue'
import { Button } from '@/components/ui/button'
import { Segmented, type SegmentOption } from '@/components/ui/segmented'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { isWebSearchUnavailable, useWebSearch } from '@/composables/useWebSearch'
import type { AnalysisStage } from '@/lib/traits'
import type { Clue, ProjectJudgement } from '@/lib/types/analysis'
import type { WebSearchHit } from '@/lib/types/websearch'

const props = defineProps<{
  projectId: string
  stage: AnalysisStage
  synthesis: ProjectJudgement | null | undefined
  /** 这一次分析的全部线索，用来把研判里的线索编号对回去 */
  clues: Clue[]
}>()
const emit = defineEmits<{ clue: [clueId: string]; trace: []; ask: [] }>()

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

/* ---------------- 分页 ---------------- */

const tab = ref('points')
const tabs = computed<SegmentOption[]>(() => {
  const source = props.synthesis
  const out: SegmentOption[] = [{ value: 'points', label: state.value === 'clean' ? '查了什么' : '推理要点', count: source?.points.length ?? 0 }]
  if (props.stage === 'mid' && state.value === 'ready') out.push({ value: 'groups', label: '关联推理', count: source?.groups.length ?? 0 })
  out.push({ value: 'next', label: state.value === 'clean' ? '还没有查到的' : '下一步核实', count: source?.next_steps.length ?? 0 })
  if ((source?.search_suggestions.length ?? 0) > 0) out.push({ value: 'search', label: '建议检索', count: source?.search_suggestions.length ?? 0 })
  return out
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
    if (!reply.ok) searchNote.value = reply.error || '本次未检索到网页'
  } catch (error) {
    hits.value = null
    searchNote.value = isWebSearchUnavailable(error) ? '全网检索当前不可用：尚未接入检索源。可先在检索平台接入。' : '检索失败，请稍后重试'
  } finally {
    searching.value = null
  }
}
</script>

<template>
  <section class="relative overflow-hidden rounded-md border border-border bg-card shadow-card" data-reasoning-panel>
    <!-- 顶上一道慧眼金细线：这一块是智能体的产出 -->
    <span class="gold-thread" aria-hidden="true" />

    <header class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 pt-4 pb-3 sm:px-6">
      <div class="flex min-w-0 items-center gap-3">
        <BrandMark :size="32" compact :animate="state === 'ready' ? 'working' : 'idle'" />
        <div class="min-w-0">
          <h2 class="text-[15px] leading-[1.35] font-semibold tracking-[0.01em] text-foreground">智能研判</h2>
          <p class="mt-0.5 text-xs leading-5 text-muted-foreground">项目级的推理、下一步核实与检索建议；每条推理均标注依据的线索</p>
        </div>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <template v-if="state === 'ready'">
          <span class="meta"><span class="num">{{ synthesis?.points.length ?? 0 }}</span> 条推理均标注依据</span>
          <span v-if="synthesis?.dropped" class="meta">另有 <span class="num">{{ synthesis.dropped }}</span> 条没有依据，未采用</span>
        </template>
        <Button variant="ghost" size="xs" class="text-muted-foreground" @click="emit('trace')">分析过程</Button>
        <Button
          variant="outline"
          size="xs"
          class="border-gold-border text-gold-strong hover:bg-gold-soft hover:text-gold-strong"
          @click="emit('ask')"
        >
          向智能体提问
        </Button>
      </div>
    </header>

    <!-- 有结论，或没有线索但写明了已查范围：分页呈现 -->
    <div v-if="state === 'ready' || state === 'clean'" class="px-5 pt-4 pb-5 sm:px-6">
      <Segmented v-model="tab" :options="tabs" class="mb-4" />

      <!-- 推理要点 -->
      <ol v-if="tab === 'points'" class="grid gap-x-8 gap-y-4 xl:grid-cols-2" data-reasoning-points>
        <li v-for="(point, index) in synthesis?.points ?? []" :key="index" class="flex gap-3">
          <span class="num mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-gold-soft text-[11.5px] font-semibold text-gold-strong">{{ index + 1 }}</span>
          <p class="text-[13.5px] leading-[1.75] text-foreground">
            <template v-for="(part, partIndex) in segmentsOf(point)" :key="partIndex">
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
        </li>
        <li v-if="!(synthesis?.points ?? []).length" class="text-[13px] leading-6 text-muted-foreground">本次没有推理要点。</li>
      </ol>

      <!-- 关联推理：每一组投标人身上，线索怎么连起来 -->
      <ul v-else-if="tab === 'groups'" class="grid gap-3 xl:grid-cols-2">
        <li v-for="(group, index) in synthesis?.groups ?? []" :key="index" class="rounded-sm border border-border bg-muted/30 p-3.5">
          <p class="text-[13.5px] font-semibold leading-6 text-foreground">{{ group.parties.join(' · ') }}</p>
          <p class="mt-1.5 text-[13px] leading-[1.75] text-foreground">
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
          <p v-if="group.assessment" class="mt-1.5 text-xs leading-5 text-muted-foreground">{{ group.assessment }}</p>
          <p v-if="group.next" class="mt-1.5 text-xs leading-5 text-muted-foreground"><span class="font-medium text-foreground">先核实：</span>{{ group.next }}</p>
        </li>
      </ul>

      <!-- 下一步核实 -->
      <ol v-else-if="tab === 'next'" class="grid gap-x-8 gap-y-3 xl:grid-cols-2">
        <li v-for="(step, index) in synthesis?.next_steps ?? []" :key="index" class="flex gap-2.5 text-[13.5px] leading-[1.7] text-foreground">
          <span class="num mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary-soft text-[11.5px] font-medium text-primary">{{ index + 1 }}</span>
          <span class="text-pretty">{{ step }}</span>
        </li>
        <li v-if="!(synthesis?.next_steps ?? []).length" class="text-[13px] leading-6 text-muted-foreground">本次没有待核实的事项。</li>
      </ol>

      <!-- 建议检索 -->
      <div v-else class="flex flex-col gap-3">
        <ul class="grid gap-3 xl:grid-cols-2">
          <li v-for="(item, index) in synthesis?.search_suggestions ?? []" :key="index" class="rounded-sm border border-border px-3.5 py-3">
            <p class="text-[13.5px] leading-6">
              <span v-if="item.target" class="font-semibold text-foreground">{{ item.target }}</span>
              <span v-if="item.why" class="text-muted-foreground">：{{ item.why }}</span>
            </p>
            <div class="mt-2 flex flex-wrap items-center gap-2">
              <code class="max-w-full truncate rounded-xs bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">{{ item.query }}</code>
              <Button variant="outline" size="xs" :disabled="searching !== null" @click="runSearch(index, item.query)">
                {{ searching === index ? '检索中…' : '全网检索' }}
              </Button>
            </div>
          </li>
        </ul>
        <div v-if="hits?.length" class="flex flex-col gap-2 border-l-2 border-gold-border pl-3">
          <p class="text-xs text-muted-foreground">检索到的网页只是线索，要打开原文核对后才算依据。</p>
          <a v-for="hit in hits" :key="hit.url" :href="hit.url" target="_blank" rel="noopener noreferrer" class="group block">
            <p class="text-[13px] font-medium leading-5 text-foreground group-hover:text-primary group-hover:underline">{{ hit.title }}</p>
            <p class="mt-0.5 line-clamp-2 text-xs leading-5 text-muted-foreground">{{ hit.snippet }}</p>
          </a>
        </div>
        <p v-if="searchNote" class="rounded-sm bg-muted/60 px-3 py-2 text-xs leading-5 text-muted-foreground">{{ searchNote }}</p>
      </div>

      <p v-if="state === 'clean'" class="mt-4 text-xs leading-5 text-muted-foreground">已查范围内没有线索，因此未生成项目级智能研判。没有线索只说明现有材料里没有命中，不等于项目没有问题。</p>
    </div>

    <!-- 模型没有参与或没有答上来：如实说明 -->
    <div v-else-if="state === 'missing'" class="mx-5 mb-5 mt-4 flex flex-col gap-3 rounded-sm border border-dashed border-line-strong px-4 py-3.5 sm:mx-6 sm:flex-row sm:items-start">
      <CircleAlert :size="18" :stroke-width="1.75" class="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
      <div class="min-w-0 flex-1">
        <p class="text-sm font-medium leading-6 text-foreground">本次未生成项目级智能研判</p>
        <p class="mt-1 text-[13px] leading-6 text-muted-foreground">{{ synthesis?.reason }}</p>
      </div>
      <Button variant="outline" size="sm" as-child>
        <RouterLink to="/agent?section=models">模型服务</RouterLink>
      </Button>
    </div>

    <!-- 本次分析早于该功能上线 -->
    <div v-else class="mx-5 mb-5 mt-4 flex flex-col gap-3 rounded-sm border border-dashed border-line-strong px-4 py-3.5 sm:mx-6 sm:flex-row sm:items-center">
      <Sparkles :size="18" :stroke-width="1.75" class="shrink-0 text-gold" aria-hidden="true" />
      <p class="min-w-0 flex-1 text-[13px] leading-6 text-muted-foreground">本次分析未生成项目级智能研判。重新分析后，系统会给出结论，并为每条推理标注依据。</p>
    </div>
  </section>
</template>

<style scoped>
section {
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
/* 依据的线索编号：慧眼金的小方片，点了回到那条线索 */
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
