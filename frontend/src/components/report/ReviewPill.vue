<script setup lang="ts">
import { computed } from 'vue'

import { REVIEW_LABEL } from '@/lib/grades'
import type { ReviewVerdictValue } from '@/lib/types/analysis'

/** 复核结论的标签：颜色、圆点、文字三重编码。已确认是绿、待核是琥珀、待复核是灰。 */
const props = defineProps<{ verdict: ReviewVerdictValue }>()

const TONE: Record<ReviewVerdictValue, string> = {
  confirmed: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  to_verify: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  pending: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
  excluded: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
}

const classes = computed(() => TONE[props.verdict])
</script>

<template>
  <span
    :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', classes]"
    :data-verdict="verdict"
  >
    <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
    {{ REVIEW_LABEL[verdict] }}
  </span>
</template>
