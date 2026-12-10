<script setup lang="ts">
/**
 * 原文对照：把一条证据画出来并高亮。
 * 三种形态：正文的一页、文档属性表、开标记录表。证据带有页面内容时由这里画；
 * 真实材料的证据没有页面内容，由调用方在 live 插槽里放阅读器。
 */
import { computed } from 'vue'

import type { Evidence } from '@/lib/types/analysis'

const props = defineProps<{ evidence: Evidence }>()

const page = computed(() => props.evidence.page)
const title = computed(() => (props.evidence.kind === 'text' ? '正文' : props.evidence.kind === 'meta' ? '文档属性' : '平台导出表'))
/** 位点与形态同名时只写一次：文档属性证据的位点本来就是“文档属性”，不写成“文档属性 · 文档属性” */
const place = computed(() => (props.evidence.locator === title.value ? title.value : `${props.evidence.locator} · ${title.value}`))
</script>

<template>
  <figure class="overflow-hidden rounded-md border border-border bg-card" data-evidence>
    <figcaption class="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border bg-muted/60 px-4 py-2 text-xs text-muted-foreground">
      <span class="font-medium tracking-[0.06em] text-foreground">{{ evidence.id }}</span>
      <span class="truncate text-foreground">{{ evidence.file_name }}</span>
      <span v-if="evidence.bidder_name" class="truncate">{{ evidence.bidder_name }}</span>
      <span class="ml-auto shrink-0">{{ place }}</span>
    </figcaption>

    <!-- 正文：一页纸 -->
    <div v-if="page?.kind === 'text'" class="mx-6 my-4 rounded-sm border border-border bg-card px-7 py-6 shadow-card">
      <p class="mb-3 text-sm font-semibold text-foreground">{{ page.heading }}</p>
      <p
        v-for="(line, index) in page.lines"
        :key="index"
        class="mb-2.5 text-sm leading-[1.9] text-foreground"
        :class="index === page.quote_index ? 'rounded-xs bg-signal/15 px-1 -mx-1 outline outline-1 outline-signal/60' : ''"
      >
        <mark v-if="index === page.quote_index" class="bg-transparent font-medium text-foreground">{{ line }}</mark>
        <template v-else>{{ line }}</template>
      </p>
    </div>

    <!-- 文档属性 -->
    <dl v-else-if="page?.kind === 'meta'" class="grid grid-cols-[112px_1fr] gap-x-4 gap-y-0 px-4 py-3 text-sm">
      <template v-for="[name, value] in page.rows" :key="name">
        <dt class="border-b border-border/70 py-2 text-muted-foreground" :class="page.highlight.includes(name) ? 'font-medium text-foreground' : ''">{{ name }}</dt>
        <dd class="border-b border-border/70 py-2 text-foreground" :class="page.highlight.includes(name) ? 'rounded-xs bg-signal/15 font-medium outline outline-1 outline-signal/60' : ''">{{ value }}</dd>
      </template>
    </dl>

    <!-- 平台导出表 -->
    <div v-else-if="page?.kind === 'platform'" class="overflow-x-auto px-4 py-3">
      <table class="w-full min-w-[720px] border-collapse text-sm">
        <thead>
          <tr>
            <th v-for="column in page.columns" :key="column" class="border-b border-border bg-muted/60 px-3 py-2 text-left text-xs font-medium text-muted-foreground">{{ column }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, rowIndex) in page.rows" :key="rowIndex">
            <td
              v-for="(cell, cellIndex) in row"
              :key="cellIndex"
              class="border-b border-border/70 px-3 py-2 text-foreground"
              :class="page.highlight_cells.some(([r, c]) => r === rowIndex && c === cellIndex) ? 'bg-signal/15 font-medium outline outline-1 outline-signal/60' : ''"
            >
              {{ cell }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="p-2">
      <slot name="live" />
    </div>
  </figure>
</template>
