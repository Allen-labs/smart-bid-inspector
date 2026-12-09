<script setup lang="ts">
import type { SourceStatus } from '@/lib/types/agent'

// 检索源状态：颜色、圆点、文字三重编码。可用是绿，需要凭据是琥珀，只能人工查询是灰。
const props = defineProps<{ status: SourceStatus }>()

const META: Record<SourceStatus, { label: string; cls: string }> = {
  available: { label: '可用', cls: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok' },
  needs_credentials: { label: '需要凭据', cls: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect' },
  manual: { label: '只能人工查询', cls: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending' },
  disabled: { label: '已停用', cls: 'border-border bg-muted text-muted-foreground' },
}
</script>

<template>
  <span
    :class="[
      'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium',
      META[props.status].cls,
    ]"
  >
    <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
    {{ META[props.status].label }}
  </span>
</template>
