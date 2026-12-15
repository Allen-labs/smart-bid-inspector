<script setup lang="ts">
/**
 * 轻量横向条形图：一行一个类别，左侧名称、中间细条、右侧数字。
 * 用于知识库构成、规则分类、风险分布这类“比大小”的小图，不依赖图表库。
 */
import { computed } from 'vue'

export interface MiniBarRow {
  label: string
  value: number
  hint?: string
  tone?: 'brand' | 'high' | 'suspect' | 'watch' | 'ok' | 'muted'
  active?: boolean
}

const props = withDefaults(
  defineProps<{
    rows: MiniBarRow[]
    /** 条长按这个最大值算；不给就用所有行里的最大值 */
    max?: number
    clickable?: boolean
  }>(),
  { clickable: false },
)
const emit = defineEmits<{ select: [label: string] }>()

const top = computed(() => Math.max(1, props.max ?? Math.max(1, ...props.rows.map((row) => row.value))))
const widthOf = (value: number) => (value > 0 ? `${Math.max(4, Math.round((value / top.value) * 100))}%` : '0%')
</script>

<template>
  <ul class="mini-bars">
    <li v-for="row in rows" :key="row.label">
      <component
        :is="clickable ? 'button' : 'div'"
        :type="clickable ? 'button' : undefined"
        class="mini-bar-row"
        :class="[clickable ? 'is-click' : '', row.active ? 'is-active' : '']"
        :title="row.hint ?? `${row.label}：${row.value}`"
        @click="clickable && emit('select', row.label)"
      >
        <span class="mb-label">{{ row.label }}</span>
        <span class="mb-track" aria-hidden="true">
          <i :class="`tone-${row.tone ?? 'brand'}`" :style="{ width: widthOf(row.value) }" />
        </span>
        <b class="num mb-value">{{ row.value }}</b>
      </component>
    </li>
  </ul>
</template>

<style scoped>
.mini-bars {
  display: grid;
  gap: 2px;
}
.mini-bar-row {
  display: grid;
  grid-template-columns: 96px minmax(60px, 1fr) 34px;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 26px;
  padding: 3px 4px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: inherit;
  text-align: left;
}
.mini-bar-row.is-click {
  cursor: pointer;
}
.mini-bar-row.is-click:hover {
  background: var(--muted);
}
.mini-bar-row.is-active {
  background: var(--primary-soft);
}
.mb-label {
  overflow: hidden;
  color: #465365;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mb-track {
  display: block;
  height: 5px;
  overflow: hidden;
  background: #edf1f5;
}
.mb-track i {
  display: block;
  height: 100%;
  background: #476c9f;
  transition: width 0.5s var(--ease-out);
}
.mb-track i.tone-high {
  background: var(--tone-high-solid);
}
.mb-track i.tone-suspect {
  background: var(--tone-suspect-solid);
}
.mb-track i.tone-watch {
  background: var(--tone-watch-solid);
}
.mb-track i.tone-ok {
  background: var(--tone-ok-solid);
}
.mb-track i.tone-muted {
  background: var(--tone-pending-solid);
}
.mb-value {
  color: #334158;
  font-size: 12px;
  font-weight: 500;
  text-align: right;
}
</style>
