<script setup lang="ts">
/**
 * 推理时间线：提出了什么假设、查了什么、得到什么结论、还缺什么。
 * 四类各有一种记号；证据编号可以点，点了由调用方跳到那条证据。
 */
import { computed } from 'vue'

import type { AnalysisStep } from '@/lib/types/analysis'

const props = withDefaults(defineProps<{ steps: AnalysisStep[]; /** 显示到第几步；不给就全显示 */ reveal?: number; onDark?: boolean }>(), { reveal: 99, onDark: false })

const emit = defineEmits<{ evidence: [id: string] }>()

const KIND: Record<AnalysisStep['kind'], { label: string; class: string; dark: string }> = {
  hypothesis: { label: '假设', class: 'border-border bg-card text-muted-foreground', dark: 'border-ink-border text-ink-text-dim' },
  evidence: { label: '取证', class: 'border-signal/50 bg-signal-soft text-foreground', dark: 'border-signal/60 text-ink-text' },
  conclusion: { label: '结论', class: 'border-primary bg-primary text-primary-foreground', dark: 'border-signal bg-signal/20 text-ink-text' },
  missing: { label: '待补', class: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect', dark: 'border-scope-suspect text-scope-suspect' },
}

const shown = computed(() => props.steps.slice(0, props.reveal))
const tag = (kind: AnalysisStep['kind']) => (props.onDark ? KIND[kind].dark : KIND[kind].class)
</script>

<template>
  <ol class="flex flex-col" data-reasoning-timeline>
    <li v-for="(step, index) in shown" :key="step.id" class="timeline-step relative flex gap-3 pb-4 last:pb-0" :style="{ animationDelay: `${index * 70}ms` }">
      <span v-if="index < shown.length - 1" class="absolute top-6 left-[27px] h-[calc(100%-16px)] w-px" :class="onDark ? 'bg-ink-border' : 'bg-border'" aria-hidden="true" />
      <span class="flex w-[56px] shrink-0 justify-center">
        <span class="mt-0.5 inline-flex h-5 items-center rounded-full border px-2 text-xs font-medium" :class="tag(step.kind)">{{ KIND[step.kind].label }}</span>
      </span>
      <p class="min-w-0 flex-1 pt-0.5 text-sm leading-[1.65]" :class="onDark ? 'text-ink-text' : 'text-foreground'">
        {{ step.text }}
        <span v-if="step.evidence_ids.length" class="whitespace-nowrap text-xs" :class="onDark ? 'text-ink-text-dim' : 'text-muted-foreground'">
          <template v-if="step.evidence_ids.length > 3">
            （<button type="button" class="tracking-[0.06em] hover:text-primary" :class="onDark ? 'hover:text-signal' : ''" @click="emit('evidence', step.evidence_ids[0]!)">{{ step.evidence_ids[0] }}</button> 至
            <button type="button" class="tracking-[0.06em] hover:text-primary" :class="onDark ? 'hover:text-signal' : ''" @click="emit('evidence', step.evidence_ids.at(-1)!)">{{ step.evidence_ids.at(-1) }}</button>）
          </template>
          <template v-else>（<template v-for="(id, i) in step.evidence_ids" :key="id"><button type="button" class="tracking-[0.06em] hover:text-primary" :class="onDark ? 'hover:text-signal' : ''" @click="emit('evidence', id)">{{ id }}</button>{{ i < step.evidence_ids.length - 1 ? '、' : '' }}</template>）</template>
        </span>
      </p>
    </li>
  </ol>
</template>

<style scoped>
.timeline-step {
  animation: step-in 180ms var(--ease-out) both;
}
@keyframes step-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
@media (prefers-reduced-motion: reduce) {
  .timeline-step {
    animation: none;
  }
}
</style>
