<script setup lang="ts">
/**
 * 关联组详情：回答“这一组的证据站不站得住”。
 * 结论在前，复核以关联组为单位；证据清单按特征分组，每条线索按三段写；
 * 文本比对把成对的相似段落左右并排。从图谱或时间线跳来时定位到那条线索。
 */
import { useQueryClient } from '@tanstack/vue-query'
import { computed, nextTick, ref, watch } from 'vue'

import ClueCard from '@/components/analysis/ClueCard.vue'
import ReviewBar from '@/components/analysis/ReviewBar.vue'
import TextCompare from '@/components/analysis/TextCompare.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import { Button } from '@/components/ui/button'
import Drawer from '@/components/ui/drawer/Drawer.vue'
import { Segmented } from '@/components/ui/segmented'
import { useAnalysis, useReviewGroup } from '@/composables/useData'
import { shortNames } from '@/lib/names'
import { CATEGORIES, REVIEW_LABEL } from '@/lib/grades'
import { openAssistant } from '@/lib/assistantBridge'
import type { RelationGroup, ReviewVerdictValue } from '@/lib/types/analysis'

const props = withDefaults(
  defineProps<{
    projectId: string
    open: boolean
    groupId: string | null
    /** 打开时定位到这条线索 */
    focusClueId?: string | null
    canReview?: boolean
  }>(),
  { focusClueId: null, canReview: false },
)
const emit = defineEmits<{ 'update:open': [value: boolean] }>()

const queryClient = useQueryClient()
const analysis = useAnalysis(props.projectId)
const { mutate: reviewGroup, isPending: reviewing } = useReviewGroup(props.projectId)

const group = computed<RelationGroup | null>(() => analysis.data.value?.groups.find((item) => item.id === props.groupId) ?? null)

const shortTitle = computed(() => {
  const current = group.value
  if (!current) return ''
  const names = shortNames(current.bidder_ids.map((id, index) => ({ id, label: current.bidder_names[index] ?? id })))
  return current.bidder_ids.map((id) => names[id]).join(' 与 ')
})
const fullTitle = computed(() => group.value?.bidder_names.join(' 与 ') ?? '')

const TONE: Record<ReviewVerdictValue, string> = {
  pending: 'border-border bg-secondary text-muted-foreground',
  confirmed: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  excluded: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
  to_verify: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
}

/* ---------------- 证据清单按特征分组 ---------------- */

type View = 'clues' | 'compare'
const view = ref<View>('clues')
const viewOptions = [
  { value: 'clues', label: '证据清单' },
  { value: 'compare', label: '文本比对' },
]

const grouped = computed(() => {
  const current = group.value
  if (!current) return []
  return CATEGORIES.map(({ key, name }) => ({ key, name, clues: current.clues.filter((clue) => clue.category === key) })).filter(
    (item) => item.clues.length > 0,
  )
})

function submitReview(verdict: 'confirmed' | 'excluded' | 'to_verify', note: string, clueIds?: string[]) {
  const current = group.value
  if (!current) return
  reviewGroup(
    { groupId: current.id, verdict, note, clue_ids: clueIds },
    {
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: ['analysis', props.projectId] })
        void queryClient.invalidateQueries({ queryKey: ['project', props.projectId] })
      },
    },
  )
}

/** 向智能体提问：带上这一组的上下文，面板在右下角打开，抽屉保持不动 */
function askAgent() {
  const current = group.value
  if (!current) return
  openAssistant({
    projectId: props.projectId,
    context: { kind: 'group', id: current.id, label: shortTitle.value },
    question: `这${current.bidder_names.length}家投标人之间的关联线索，哪一条最硬？下一步先核实什么？`,
  })
}

/* ---------------- 从图谱跳来时定位到那条线索 ---------------- */

const clueEls = new Map<string, HTMLElement>()
const registerClue = (id: string) => (el: unknown) => {
  if (el) clueEls.set(id, el as HTMLElement)
  else clueEls.delete(id)
}
const flashId = ref<string | null>(null)
let flashTimer: ReturnType<typeof setTimeout> | undefined

watch(
  () => [props.open, props.groupId, props.focusClueId] as const,
  async ([open, , clueId]) => {
    if (!open || !clueId) return
    view.value = 'clues'
    await nextTick()
    await new Promise((resolve) => setTimeout(resolve, 120))
    const el = clueEls.get(clueId)
    el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    flashId.value = clueId
    if (flashTimer) clearTimeout(flashTimer)
    flashTimer = setTimeout(() => {
      flashId.value = null
    }, 2400)
  },
  { immediate: true },
)
</script>

<template>
  <Drawer :open="open" :title="shortTitle" :description="fullTitle" class="max-w-[960px]" @update:open="emit('update:open', $event)">
    <div v-if="group" class="flex flex-col gap-4">
      <!-- 头部：等级、复核状态、法定情形，以及向智能体提问 -->
      <div class="flex flex-wrap items-center gap-2">
        <GradeBadge :grade="group.grade" size="md" />
        <span :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', TONE[group.review.verdict]]">
          <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
          {{ REVIEW_LABEL[group.review.verdict] }}
        </span>
        <span v-if="group.statutory" class="text-xs font-medium text-grade-high">含法定情形</span>
        <Button variant="outline" size="xs" class="ml-auto border-gold-border text-gold-strong hover:bg-gold-soft hover:text-gold-strong" @click="askAgent">
          向智能体提问
        </Button>
      </div>

      <!-- 模型综合这一组的结论 -->
      <p class="text-sm leading-[1.75] text-foreground">{{ group.conclusion }}</p>

      <!-- 复核以关联组为单位 -->
      <ReviewBar :review="group.review" :can-review="canReview" subject="这个关联组" :pending="reviewing" @submit="(verdict, note) => submitReview(verdict, note)" />

      <!-- 证据清单 / 文本比对 -->
      <div class="flex items-center justify-between gap-3">
        <Segmented v-model="view" :options="viewOptions" />
        <p class="text-xs text-muted-foreground">
          <span class="num">{{ group.clue_count }}</span> 条线索 · 按<span class="num">{{ grouped.length }}</span> 类特征分组
        </p>
      </div>

      <TextCompare v-if="view === 'compare'" :group="group" />

      <div v-else class="flex flex-col gap-5">
        <section v-for="item in grouped" :key="item.key">
          <h3 class="flex items-center gap-2 text-sm font-semibold text-foreground">
            {{ item.name }}
            <span class="num text-xs font-normal text-muted-foreground">{{ item.clues.length }} 条</span>
          </h3>
          <div class="mt-2 flex flex-col gap-3">
            <div v-for="clue in item.clues" :key="clue.id" :ref="registerClue(clue.id)">
              <ClueCard
                :clue="clue"
                :can-review="canReview"
                :highlight="flashId === clue.id"
                :review-pending="reviewing"
                @review="(verdict, note) => submitReview(verdict, note, [clue.id])"
              />
            </div>
          </div>
        </section>
      </div>
    </div>
    <p v-else class="text-sm text-muted-foreground">没有找到这个关联组，可能结果已经更新。</p>
  </Drawer>
</template>
