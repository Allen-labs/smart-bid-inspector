<script setup lang="ts">
/**
 * 关联组卡：成员、风险等级、几类特征几条线索、最硬的一条证据、复核状态。
 * 点卡片或“查看证据”打开关联组详情。
 */
import { computed } from 'vue'
import { ChevronRight, FileSearch, FileText, Gavel } from '@lucide/vue'

import GradeBadge from '@/components/common/GradeBadge.vue'
import { REVIEW_LABEL } from '@/lib/grades'
import type { RelationGroup, ReviewVerdictValue } from '@/lib/types/analysis'

const props = withDefaults(defineProps<{ group: RelationGroup; highlighted?: boolean }>(), { highlighted: false })
const emit = defineEmits<{ open: [] }>()

const TONE: Record<ReviewVerdictValue, string> = {
  pending: 'border-border bg-secondary text-muted-foreground',
  confirmed: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  excluded: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
  to_verify: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
}

const members = computed(() =>
  props.group.bidder_names.length === 2 ? props.group.bidder_names.join(' 与 ') : props.group.bidder_names.join('、'),
)
const categoryCount = computed(() => new Set(props.group.clues.map((clue) => clue.category)).size)
const excluded = computed(() => props.group.review.verdict === 'excluded')
</script>

<template>
  <article
    role="button"
    tabindex="0"
    :aria-label="`查看 ${members} 的证据`"
    class="rounded-panel cursor-pointer border bg-card p-4 shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
    :class="[excluded ? 'opacity-60 saturate-50' : '', highlighted ? 'border-primary outline outline-2 outline-primary' : 'border-border']"
    @click="emit('open')"
    @keydown.enter="emit('open')"
  >
    <div class="flex items-start justify-between gap-3">
      <div class="flex min-w-0 flex-col gap-1.5">
        <h3 class="text-[15px] leading-snug font-semibold text-foreground">{{ members }}</h3>
        <div class="flex flex-wrap items-center gap-2">
          <GradeBadge :grade="group.grade" />
          <span :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', TONE[group.review.verdict]]">
            <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
            {{ REVIEW_LABEL[group.review.verdict] }}
          </span>
        </div>
      </div>
      <span class="flex shrink-0 items-center gap-0.5 pt-0.5">
        <span
          class="inline-flex items-center gap-1.5 rounded-sm border border-border bg-background px-2.5 py-1.5 text-[13px] font-medium text-primary transition-colors duration-150 hover:bg-primary-soft"
        >
          <FileSearch :size="14" :stroke-width="1.75" aria-hidden="true" />
          查看证据
        </span>
        <ChevronRight :size="16" :stroke-width="1.75" class="text-muted-foreground" aria-hidden="true" />
      </span>
    </div>

    <p class="mt-2.5 text-[13px] text-muted-foreground">
      <span class="num">{{ categoryCount }}</span> 类特征 · <span class="num">{{ group.clue_count }}</span> 条线索<template v-if="group.statutory">
        · <span class="inline-flex items-center gap-1 font-medium text-grade-high"><Gavel :size="12" :stroke-width="1.75" aria-hidden="true" />含法定情形</span></template>
    </p>

    <div class="mt-2.5 flex items-start gap-1.5 border-t border-border pt-2.5">
      <FileText :size="14" :stroke-width="1.75" class="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
      <p class="min-w-0 text-[13px] leading-[1.6] text-foreground">
        <span class="text-muted-foreground">最硬证据：</span>{{ group.hardest.text }}
      </p>
    </div>
  </article>
</template>
