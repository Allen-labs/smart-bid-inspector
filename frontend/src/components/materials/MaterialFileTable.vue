<script setup lang="ts">
/**
 * 一类材料的文件列表。文件名能打开的（真实项目、后端有原件）做成可点，弹出在线阅读器；
 * 解析失败的行用“重点”色标出，并写清怎么办。
 * 四列：文件名（投标人、上传时间并进第二行）/ 页数 / 大小 / 解析状态。
 * 之前六列并排，在 1440 的窄栏里最后一列会被挤到滚动区外面，读不全。
 */
import { FileWarning } from '@lucide/vue'
import { computed } from 'vue'

import MaterialRowActions from '@/components/materials/MaterialRowActions.vue'
import { formatBytes, formatTime, PARSE_LABEL } from '@/lib/format'
import { coreOf } from '@/lib/names'
import type { MaterialItem } from '@/lib/types/analysis'
import type { Bidder, Document, DocumentRole } from '@/lib/types/project'

const props = defineProps<{
  items: MaterialItem[]
  openable: boolean
  showBidder: boolean
  /** 材料所属的项目与角色：行的操作要用 */
  projectId: string
  role: DocumentRole
  bidders?: Bidder[]
  /** 能不能改这份材料（有材料管理权限且是真实项目） */
  canEdit?: boolean
}>()
const emit = defineEmits<{ open: [item: MaterialItem] }>()

/** 行操作组件要一份 Document 形状的材料；材料页的数据本来就是同一个接口来的 */
function asDocument(item: MaterialItem): Document {
  return {
    id: item.id,
    project_id: props.projectId,
    bidder_id: item.bidder_id,
    bidder_name: item.bidder_name,
    role: props.role,
    title: item.title,
    file_name: item.file_name,
    mime: item.mime ?? '',
    size: item.size,
    page_count: item.page_count,
    version: item.version,
    parse_status: item.parse_status,
    created_at: item.uploaded_at,
  }
}

/** 状态的呈现：已解析 / 解析中 / 解析失败 / 待解析 */
const statusTone: Record<MaterialItem['parse_status'], string> = {
  parsed: 'text-grade-ok',
  pending: 'text-muted-foreground',
  failed: 'text-grade-high',
}

/** 第二行小字：谁的文件、什么时候传的 */
const metaOf = (item: MaterialItem): string => {
  const parts: string[] = []
  if (props.showBidder) parts.push(item.bidder_name ? coreOf(item.bidder_name) : '未归属投标人')
  parts.push(`上传 ${formatTime(item.uploaded_at, false)}`)
  return parts.join(' · ')
}

const hasFailed = computed(() => props.items.some((item) => item.parse_status === 'failed'))
</script>

<template>
  <div v-if="items.length" class="overflow-x-auto">
    <table class="w-full min-w-[420px] table-fixed text-left text-[13px]">
      <colgroup>
        <col />
        <col class="w-[52px]" />
        <col class="w-[72px]" />
        <col class="w-[88px]" />
        <col v-if="canEdit" class="w-[44px]" />
      </colgroup>
      <thead>
        <tr class="border-b border-border bg-muted/60 text-xs whitespace-nowrap text-muted-foreground">
          <th scope="col" class="px-5 py-2 font-medium">文件名</th>
          <th scope="col" class="px-2 py-2 text-right font-medium">页数</th>
          <th scope="col" class="px-3 py-2 text-right font-medium">大小</th>
          <th scope="col" class="px-5 py-2 font-medium">解析状态</th>
          <th v-if="canEdit" scope="col" class="px-2 py-2"><span class="sr-only">操作</span></th>
        </tr>
      </thead>
      <tbody class="divide-y divide-border">
        <tr
          v-for="item in items"
          :key="item.id"
          :class="item.parse_status === 'failed' ? 'bg-grade-high-bg' : 'hover:bg-muted/60'"
          class="transition-colors duration-150"
        >
          <td class="px-5 py-2.5 align-top">
            <button
              v-if="openable"
              type="button"
              class="block max-w-full truncate text-left text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              :title="`查看原文：${item.file_name}`"
              @click="emit('open', item)"
            >
              {{ item.file_name }}
            </button>
            <span v-else class="block max-w-full truncate" :title="item.file_name">{{ item.file_name }}</span>
            <p class="mt-0.5 truncate text-xs text-foreground-3" :title="metaOf(item)">{{ metaOf(item) }}</p>
            <p v-if="item.parse_status === 'failed'" class="mt-1 flex items-start gap-1.5 text-xs leading-[1.6] text-grade-high">
              <FileWarning :size="14" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
              <span>解析失败：多半是没有文字层的扫描件，需要文字识别后重新上传带文字层的版本。</span>
            </p>
          </td>
          <td class="px-2 py-2.5 text-right align-top whitespace-nowrap tabular-nums text-muted-foreground">{{ item.page_count || '—' }}</td>
          <td class="px-3 py-2.5 text-right align-top whitespace-nowrap tabular-nums text-muted-foreground">{{ formatBytes(item.size) }}</td>
          <td class="px-5 py-2.5 align-top">
            <span :class="['inline-flex items-center gap-1.5 whitespace-nowrap font-medium', statusTone[item.parse_status]]">
              <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
              {{ PARSE_LABEL[item.parse_status] ?? item.parse_status }}
            </span>
            <p v-if="item.version > 1" class="mt-0.5 text-xs text-muted-foreground">第 {{ item.version }} 版</p>
          </td>
          <td v-if="canEdit" class="px-2 py-2.5 text-right align-top">
            <MaterialRowActions
              :project-id="projectId"
              :document="asDocument(item)"
              :role="role"
              :bidders="bidders ?? []"
              :can-edit="Boolean(canEdit)"
            />
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="hasFailed" class="border-t border-border px-5 py-2 text-xs text-muted-foreground">
      红色行是没解析成功的文件；不重新上传也能继续分析，只是这几份不参与比对。
    </p>
  </div>
  <p v-else class="px-5 py-6 text-sm text-muted-foreground">
    这一类还没有材料。
    <template v-if="openable">要补哪一类，看上面“还缺什么”，或直接在下方上传。</template>
  </p>
</template>
