<script setup lang="ts">
/**
 * 本次分析的六段链路：材料与解析 → 规则比对 → 企业关联与历史投标 → 智能研判 → 知识检索 → 人工复核。
 * 状态与一句话摘要全部来自这次运行的追踪记录，不表示项目的能力开关。
 */
import { BookOpen, Bot, CheckCircle2, FileText, Link2, SlidersHorizontal } from '@lucide/vue'
import { computed } from 'vue'

import type { TraceLink, TraceStatus } from '@/lib/types/trace'

const props = defineProps<{ links: TraceLink[] }>()

const ICON: Record<string, typeof FileText> = {
  materials: FileText,
  rules: SlidersHorizontal,
  entities: Link2,
  model: Bot,
  retrieval: BookOpen,
  review: CheckCircle2,
}

const STATUS_LABEL: Record<string, string> = {
  done: '完成',
  skipped: '未触发',
  pending: '待复核',
  failed: '未完成',
  running: '分析中',
  queued: '排队中',
  partial: '部分完成',
}

const rows = computed(() =>
  props.links.map((link) => ({
    ...link,
    icon: ICON[link.key] ?? FileText,
    off: link.status !== 'done',
    label: STATUS_LABEL[(link.status ?? '') as string] ?? link.status ?? '未记录',
  })),
)

const statusClass = (status: TraceStatus): string => {
  if (status === 'done') return 'cap-status done'
  if (status === 'pending') return 'cap-status pending'
  return 'cap-status off'
}
</script>

<template>
  <div class="capability-line" aria-label="本次分析链路">
    <div v-for="row in rows" :key="row.key" class="capability" :class="row.off ? 'off' : ''">
      <span :class="statusClass(row.status)">{{ row.label }}</span>
      <div class="cap-body">
        <b><component :is="row.icon" :size="14" :stroke-width="1.75" aria-hidden="true" />{{ row.name }}</b>
        <span>{{ row.summary }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.capability-line {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-top: 14px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #dde4ed;
  border-radius: 10px;
  box-shadow: 0 1px 2px rgba(22, 35, 60, 0.025);
}
.capability {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  min-height: 70px;
  padding: 12px 18px;
  border-bottom: 1px solid #e1e7ee;
  color: #51627c;
  font-size: 13px;
}
.capability:nth-child(3n + 1),
.capability:nth-child(3n + 2) {
  border-right: 1px solid #e1e7ee;
}
.capability:nth-last-child(-n + 3) {
  border-bottom: 0;
}
.capability.off :deep(svg) {
  color: var(--tone-pending-solid);
}
.cap-body {
  min-width: 0;
}
.capability b {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #34435d;
  font-size: 14px;
  font-weight: 500;
}
.capability b :deep(svg) {
  color: var(--primary);
  flex: none;
}
.capability .cap-body span {
  display: block;
  margin-top: 4px;
  color: #65758f;
  font-size: 13px;
  line-height: 1.65;
}
.cap-status {
  flex: 0 0 auto;
  margin-top: 2px;
  padding: 3px 5px;
  border-radius: 3px;
  font-size: 12px;
  white-space: nowrap;
}
.cap-status.done {
  background: #ecfdf3;
  color: var(--tone-ok);
}
.cap-status.pending {
  background: #fffaeb;
  color: #a5470a;
}
.cap-status.off {
  background: #f1f3f6;
  color: #65748b;
}
@media (max-width: 1200px) {
  .capability-line {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .capability:nth-child(3n + 1),
  .capability:nth-child(3n + 2) {
    border-right: 0;
  }
  .capability:nth-child(odd) {
    border-right: 1px solid #e1e7ee;
  }
  .capability:nth-last-child(-n + 3) {
    border-bottom: 1px solid #e1e7ee;
  }
  .capability:nth-last-child(-n + 2) {
    border-bottom: 0;
  }
}
@media (max-width: 750px) {
  .capability-line {
    grid-template-columns: 1fr;
  }
  .capability,
  .capability:nth-child(odd) {
    border-right: 0;
    border-bottom: 1px solid #e1e7ee;
  }
}
</style>
