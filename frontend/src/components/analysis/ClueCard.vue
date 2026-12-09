<script setup lang="ts">
/**
 * 线索卡：一条线索按三段写——原文在哪里、为什么值得关注、下一步核实什么。
 * 证据编号并列在第一段，点开就地画出那一页（夹具证据）或用阅读器打开（真实材料的证据没有页面内容）。
 * 底部一行并列规则等级、模型意见与最终等级，三者不一致时有标记；旁附误报反馈与单条线索复核。
 */
import { ArrowDown, ArrowRight, Flag, Gavel } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import ReviewBar from '@/components/analysis/ReviewBar.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import EvidenceView from '@/components/viz/EvidenceView.vue'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'
import { ruleLibrarySource } from '@/lib/data'
import { CATEGORY_NAME, gradeRank } from '@/lib/grades'
import type { Clue, Evidence, ModelOpinion } from '@/lib/types/analysis'

const props = withDefaults(
  defineProps<{
    clue: Clue
    canReview?: boolean
    /** 从图谱或时间线跳过来时短暂高亮 */
    highlight?: boolean
    reviewPending?: boolean
  }>(),
  { canReview: false, highlight: false, reviewPending: false },
)
const emit = defineEmits<{ review: [verdict: 'confirmed' | 'excluded' | 'to_verify', note: string] }>()

const viewer = useDocumentViewer()

/* ---------------- 第一段：原文在哪里 ---------------- */

/** 展开着的证据；一条线索有几条证据就并列几个标签，默认展开第一个 */
const expanded = ref<Set<number>>(new Set([0]))
function toggle(index: number) {
  const next = new Set(expanded.value)
  if (next.has(index)) next.delete(index)
  else next.add(index)
  expanded.value = next
}
const openInViewer = (evidence: Evidence) =>
  viewer.show({
    documentId: evidence.document_id,
    title: evidence.file_name,
    fileName: evidence.file_name,
    page: evidence.page_no || null,
    bbox: evidence.bbox,
    quote: evidence.quote,
  })

/* ---------------- 第二段的模型意见 ---------------- */

const OPINION_TONE: Record<ModelOpinion, string> = {
  支持: 'text-grade-ok',
  推翻: 'text-grade-high',
  存疑: 'text-grade-suspect',
}

/** 规则等级与最终等级不一致：强规则命中、模型存疑时只降一级 */
const downgraded = computed(() => gradeRank(props.clue.grade) > gradeRank(props.clue.rule_grade))
/** 模型存疑但最终等级没有变：留给人工确认 */
const toHuman = computed(() => !downgraded.value && props.clue.model_opinion === '存疑')

/* ---------------- 误报反馈：填一句理由，反馈到规则库 ---------------- */

const reportOpen = ref(false)
const reportNote = ref('')
const reportDone = ref(false)
const reportBusy = ref(false)
async function report() {
  const note = reportNote.value.trim()
  if (!note || reportBusy.value) return
  reportBusy.value = true
  try {
    await ruleLibrarySource.reportFalsePositive(props.clue.rule_id, note)
    reportDone.value = true
    reportOpen.value = false
    reportNote.value = ''
    toast.success('已反馈到规则库')
  } catch {
    toast.error('没有反馈成功，请稍后再试')
  } finally {
    reportBusy.value = false
  }
}
</script>

<template>
  <article
    :data-clue="clue.id"
    class="rounded-md border bg-card p-4 transition-shadow duration-200"
    :class="highlight ? 'border-primary outline outline-2 outline-primary' : 'border-border'"
  >
    <!-- 标题行 -->
    <header class="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5">
      <div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <h4 class="text-sm font-semibold text-foreground">{{ clue.title }}</h4>
        <span class="inline-flex shrink-0 items-center rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{{ CATEGORY_NAME[clue.category] }}</span>
        <span
          v-if="clue.weight === 'statutory'"
          class="inline-flex shrink-0 items-center gap-1 rounded-full border border-grade-high-border bg-grade-high-bg px-2 py-0.5 text-xs font-medium text-grade-high"
        >
          <Gavel :size="12" :stroke-width="1.75" aria-hidden="true" />
          法定情形
        </span>
      </div>
    </header>

    <!-- 第一段：原文在哪里 -->
    <section class="mt-3">
      <h5 class="text-xs font-medium text-muted-foreground">原文在哪里</h5>
      <div class="mt-1.5 flex flex-wrap items-center gap-1.5">
        <button
          v-for="(evidence, index) in clue.evidence"
          :key="evidence.id"
          type="button"
          class="num inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-xs font-medium tracking-[0.06em] uppercase transition-colors duration-150"
          :class="expanded.has(index) ? 'border-primary bg-primary-soft text-primary' : 'border-border bg-card text-muted-foreground hover:border-line-strong hover:text-foreground'"
          :aria-expanded="expanded.has(index)"
          @click="toggle(index)"
        >
          {{ evidence.id }}
          <span class="font-sans text-[12px] font-normal tracking-normal normal-case opacity-80">{{ evidence.bidder_name ?? evidence.locator }}</span>
        </button>
      </div>
      <div v-for="(evidence, index) in clue.evidence" v-show="expanded.has(index)" :key="evidence.id" class="mt-2">
        <EvidenceView :evidence="evidence">
          <template v-if="!evidence.page" #live>
            <div class="flex flex-col gap-2 p-2">
              <blockquote class="border-l-2 border-line-strong pl-3 text-sm leading-[1.7] text-foreground">{{ evidence.quote }}</blockquote>
              <div>
                <Button variant="outline" size="xs" @click="openInViewer(evidence)">在阅读器中打开原文</Button>
              </div>
            </div>
          </template>
        </EvidenceView>
      </div>
    </section>

    <!-- 第二段：为什么值得关注。事实白底、推断主色浅底 -->
    <section class="mt-3">
      <h5 class="text-xs font-medium text-muted-foreground">为什么值得关注</h5>
      <div class="mt-1.5 grid gap-2 lg:grid-cols-2">
        <div class="rounded-sm border border-border bg-card p-3">
          <p class="text-xs font-medium text-muted-foreground">事实</p>
          <p class="mt-1 text-sm leading-[1.7] text-foreground">{{ clue.fact }}</p>
        </div>
        <div class="rounded-sm bg-primary-soft p-3">
          <p class="text-xs font-medium text-primary">推断</p>
          <p class="mt-1 text-sm leading-[1.7] text-foreground">{{ clue.inference }}</p>
        </div>
      </div>
    </section>

    <!-- 第三段：下一步核实什么 -->
    <section class="mt-3">
      <h5 class="text-xs font-medium text-muted-foreground">下一步核实什么</h5>
      <div class="mt-1.5 flex items-start gap-2">
        <span class="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary-soft text-primary" aria-hidden="true">
          <ArrowRight :size="12" :stroke-width="1.75" />
        </span>
        <p class="text-sm leading-[1.7] text-foreground">{{ clue.next_step }}</p>
      </div>
    </section>

    <!-- 规则等级、模型意见、最终等级并排 -->
    <div class="mt-3 grid grid-cols-3 divide-x divide-border rounded-sm border border-border bg-muted/40 text-center">
      <div class="px-2 py-2">
        <p class="text-[12px] text-muted-foreground">规则等级</p>
        <p class="mt-1 text-sm font-medium text-foreground num">{{ clue.rule_grade }}</p>
      </div>
      <div class="px-2 py-2">
        <p class="text-[12px] text-muted-foreground">模型意见</p>
        <p v-if="clue.model_opinion" class="mt-1">
          <Tooltip>
            <TooltipTrigger as-child>
              <button type="button" class="text-sm font-medium underline decoration-dotted underline-offset-4" :class="OPINION_TONE[clue.model_opinion]">
                {{ clue.model_opinion }}
              </button>
            </TooltipTrigger>
            <TooltipContent class="max-w-80 whitespace-normal leading-relaxed"><span class="font-medium">模型意见：{{ clue.model_opinion }}。</span>{{ clue.model_reason }}</TooltipContent>
          </Tooltip>
        </p>
        <p v-else class="mt-1 text-sm text-muted-foreground">没有送模型</p>
      </div>
      <div class="px-2 py-2">
        <p class="text-[12px] text-muted-foreground">最终等级</p>
        <p class="mt-1 flex items-center justify-center gap-1.5 text-sm font-medium text-foreground">
          <span class="num">{{ clue.grade }}</span>
          <span
            v-if="downgraded"
            class="inline-flex items-center gap-0.5 rounded-full border border-grade-suspect-border bg-grade-suspect-bg px-1.5 py-0.5 text-[12px] font-medium text-grade-suspect"
          >
            <ArrowDown :size="10" :stroke-width="1.75" aria-hidden="true" />
            已降一级
          </span>
          <span
            v-else-if="toHuman"
            class="inline-flex items-center rounded-full border border-grade-pending-border bg-grade-pending-bg px-1.5 py-0.5 text-[12px] font-medium text-grade-pending"
          >
            转人工确认
          </span>
        </p>
      </div>
    </div>

    <!-- 误报反馈 + 单条线索复核 -->
    <footer class="mt-3 flex flex-col gap-2.5 border-t border-border pt-3">
      <div v-if="!reportDone" class="flex flex-wrap items-center gap-2">
        <Button v-if="!reportOpen" variant="ghost" size="xs" class="text-muted-foreground" @click="reportOpen = true">
          <Flag :size="13" :stroke-width="1.75" aria-hidden="true" />
          误报
        </Button>
        <template v-else>
          <Input v-model="reportNote" class="h-7 max-w-xs flex-1 bg-card text-[13px]" placeholder="写一句为什么是误报" aria-label="误报理由" @keydown.enter="report" />
          <Button size="xs" :disabled="!reportNote.trim() || reportBusy" @click="report">提交</Button>
          <Button variant="ghost" size="xs" class="text-muted-foreground" @click="reportOpen = false">收起</Button>
        </template>
      </div>
      <p v-else class="text-xs text-muted-foreground">已反馈到规则库</p>

      <ReviewBar :review="clue.review" :can-review="canReview" subject="这条线索" :pending="reviewPending" @submit="(verdict, note) => emit('review', verdict, note)" />
    </footer>
  </article>
</template>
