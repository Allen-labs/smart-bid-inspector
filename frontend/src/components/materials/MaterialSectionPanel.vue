<script setup lang="ts">
/**
 * 一类材料的面板：标题与用途、份数与解析状态、招标文件体检入口（仅招标文件），下面是文件表。
 * 材料页把四类材料按主次排布：招标文件、投标文件各占整行，平台导出表与评标资料并排。
 */
import { FileWarning, ScanSearch } from '@lucide/vue'

import Panel from '@/components/common/Panel.vue'
import type { MaterialItem, MaterialSection } from '@/lib/types/analysis'
import type { Bidder } from '@/lib/types/project'

import MaterialFileTable from './MaterialFileTable.vue'

defineProps<{
  section: MaterialSection
  openable: boolean
  projectId: string
  bidders?: Bidder[]
  canEdit?: boolean
}>()
const emit = defineEmits<{ open: [item: MaterialItem]; tenderCheck: [] }>()
</script>

<template>
  <Panel :title="section.label" :description="section.purpose" flush>
    <template #actions>
      <div class="flex flex-wrap items-center gap-2">
        <span class="rounded-full border border-border bg-secondary px-2 py-0.5 text-xs tabular-nums text-muted-foreground">
          {{ section.items.length }} 份
        </span>
        <span
          v-if="section.items.some((item) => item.parse_status === 'failed')"
          class="inline-flex items-center gap-1 rounded-full border border-grade-high-border bg-grade-high-bg px-2 py-0.5 text-xs font-medium text-grade-high"
        >
          <FileWarning :size="12" :stroke-width="1.75" aria-hidden="true" />
          {{ section.items.filter((item) => item.parse_status === 'failed').length }} 份解析失败
        </span>
        <span
          v-else-if="section.items.some((item) => item.parse_status === 'pending')"
          class="inline-flex items-center gap-1 rounded-full border border-border bg-secondary px-2 py-0.5 text-xs text-muted-foreground"
        >
          {{ section.items.filter((item) => item.parse_status === 'pending').length }} 份未读取
        </span>
        <button
          v-if="section.role === 'tender'"
          type="button"
          class="inline-flex h-7 items-center gap-1 rounded-sm border border-border bg-card px-2.5 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:text-primary"
          data-tender-check
          @click="emit('tenderCheck')"
        >
          <ScanSearch :size="13" :stroke-width="1.75" aria-hidden="true" />
          招标文件体检
        </button>
      </div>
    </template>
    <MaterialFileTable
      :items="section.items"
      :openable="openable"
      :show-bidder="section.role === 'bid'"
      :project-id="projectId"
      :role="section.role"
      :bidders="bidders"
      :can-edit="canEdit"
      @open="emit('open', $event)"
    />
  </Panel>
</template>
