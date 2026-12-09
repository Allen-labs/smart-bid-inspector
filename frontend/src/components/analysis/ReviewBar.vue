<script setup lang="ts">
/**
 * 复核条：确认、排除、待核三个结论，必须写一句理由。
 * 关联组与单条线索共用；提交由调用方完成，这里负责收集与展示复核留痕。
 */
import { computed, ref } from 'vue'

import { Button } from '@/components/ui/button'
import { Segmented } from '@/components/ui/segmented'
import { Textarea } from '@/components/ui/textarea'
import { formatTime } from '@/lib/format'
import { REVIEW_LABEL, REVIEW_OPTIONS } from '@/lib/grades'
import type { ReviewState, ReviewVerdict } from '@/lib/types/analysis'

const props = withDefaults(
  defineProps<{
    review: ReviewState
    canReview: boolean
    /** 复核对象，用在理由输入框的提示里 */
    subject?: string
    pending?: boolean
  }>(),
  { subject: '复核', pending: false },
)
const emit = defineEmits<{ submit: [verdict: ReviewVerdict, note: string] }>()

const verdict = ref<ReviewVerdict>('confirmed')
const note = ref('')

const TONE: Record<ReviewVerdict, string> = {
  confirmed: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  excluded: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
  to_verify: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
}

const options = REVIEW_OPTIONS.map(({ value, label }) => ({ value, label }))
const hint = computed(() => REVIEW_OPTIONS.find((option) => option.value === verdict.value)?.hint ?? '')
const canSubmit = computed(() => note.value.trim().length > 0 && !props.pending)

function submit() {
  if (!canSubmit.value) return
  emit('submit', verdict.value, note.value.trim())
  note.value = ''
}
</script>

<template>
  <div class="rounded-md border border-border bg-muted/40 p-3" data-review-bar>
    <!-- 现在的复核结论与留痕 -->
    <div v-if="review.verdict !== 'pending'" class="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <span :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', TONE[review.verdict]]">
        <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
        {{ REVIEW_LABEL[review.verdict] }}
      </span>
      <span v-if="review.reviewer" class="text-xs text-muted-foreground">
        复核人 {{ review.reviewer }} · <span class="num">{{ formatTime(review.reviewed_at) }}</span>
      </span>
      <span v-if="review.note" class="text-xs text-muted-foreground">{{ review.note }}</span>
      <span v-if="review.history.length > 1" class="num text-xs text-foreground-3">共复核 {{ review.history.length }} 次</span>
    </div>
    <p v-else class="text-xs text-muted-foreground">还没有复核</p>

    <!-- 复核表单：必须写理由 -->
    <div v-if="canReview" class="mt-3 flex flex-col gap-2 border-t border-border pt-3">
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Segmented v-model="verdict" :options="options" />
        <span class="text-xs text-muted-foreground">{{ hint }}</span>
      </div>
      <Textarea v-model="note" rows="2" class="min-h-14 bg-card text-sm" placeholder="写一句复核理由（必填）" :aria-label="`${subject}复核理由`" />
      <div class="flex items-center justify-end gap-2">
        <Button size="sm" :disabled="!canSubmit" @click="submit">{{ pending ? '提交中…' : '提交复核' }}</Button>
      </div>
    </div>
  </div>
</template>
