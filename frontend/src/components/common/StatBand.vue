<script setup lang="ts">
/**
 * 页头下的关键数字带：一行等宽数字，竖向发丝线分隔，不带卡片外框。
 * 与总览的指标带同一语言：先给规模与状态，再给下面的工作区。
 */
export interface StatBandItem {
  key?: string
  label: string
  value: string | number
  unit?: string
  hint?: string
  tone?: 'default' | 'high' | 'suspect' | 'ok' | 'primary' | 'muted'
}

withDefaults(defineProps<{ items: StatBandItem[]; compact?: boolean }>(), { compact: false })
</script>

<template>
  <section class="stat-band" :class="compact ? 'is-compact' : ''" aria-label="关键数字">
    <div v-for="item in items" :key="item.key ?? item.label" class="stat-cell" :title="item.hint">
      <span class="stat-label">{{ item.label }}</span>
      <b class="num stat-value" :class="item.tone ? `tone-${item.tone}` : ''">
        {{ item.value }}<small v-if="item.unit">{{ item.unit }}</small>
      </b>
      <em v-if="item.hint" class="stat-hint">{{ item.hint }}</em>
    </div>
    <div v-if="$slots.default" class="stat-tail"><slot /></div>
  </section>
</template>

<style scoped>
.stat-band {
  display: flex;
  flex-wrap: wrap;
  align-items: stretch;
  padding: 2px 0 16px;
  border-bottom: 1px solid var(--border);
}
.stat-cell {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  min-width: 122px;
  padding: 0 24px;
  border-left: 1px solid var(--border);
}
.stat-cell:first-child {
  padding-left: 0;
  border-left: 0;
}
.stat-label {
  color: #667386;
  font-size: 12px;
}
.stat-value {
  margin-top: 4px;
  color: #17202e;
  font-size: 26px;
  line-height: 1.2;
  font-weight: 600;
  letter-spacing: -0.01em;
}
.stat-value small {
  margin-left: 3px;
  color: #667386;
  font-size: 12px;
  font-weight: 400;
}
.stat-hint {
  margin-top: 3px;
  color: #7b8899;
  font-size: 12px;
  font-style: normal;
  line-height: 1.4;
}
.tone-high {
  color: var(--tone-high);
}
.tone-suspect {
  color: var(--tone-suspect);
}
.tone-ok {
  color: var(--tone-ok);
}
.tone-primary {
  color: var(--primary);
}
.tone-muted {
  color: var(--tone-pending);
}
.stat-tail {
  display: flex;
  flex: 1;
  min-width: 200px;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.is-compact .stat-value {
  font-size: 22px;
}
@media (max-width: 760px) {
  .stat-band {
    gap: 14px 0;
  }
  .stat-cell {
    min-width: 50%;
    padding: 0 16px;
  }
  .stat-cell:nth-child(odd) {
    padding-left: 0;
    border-left: 0;
  }
}
</style>
