<script setup lang="ts">
import { CloudUpload } from '@lucide/vue'
import { ref } from 'vue'

import UploadQueueList from '@/components/wizard/UploadQueueList.vue'
import { useUploadQueue } from '@/composables/useUploadQueue'
import { ACCEPTED_EXTENSIONS } from '@/lib/format'
import type { DocumentRole } from '@/lib/types'
import { cn } from '@/lib/utils'

const props = withDefaults(
  defineProps<{
    projectId: string
    role: DocumentRole
    /** 投标文件必须带上归属的投标人；其他材料为空 */
    bidderId?: string | null
    label: string
    /** 已经有材料时用矮一行的那种 */
    compact?: boolean
  }>(),
  { bidderId: null, compact: false },
)

const { tasks, upload, retry, cancel, dismiss } = useUploadQueue(() => props.projectId)
const input = ref<HTMLInputElement | null>(null)
const dragging = ref(false)

function submit(files: File[]) {
  if (files.length) upload(files, props.role, props.bidderId ?? null)
}
function onDrop(event: DragEvent) {
  dragging.value = false
  submit(Array.from(event.dataTransfer?.files ?? []))
}
function onChange(event: Event) {
  const element = event.target as HTMLInputElement
  submit(Array.from(element.files ?? []))
  element.value = '' // 同一个文件可以再次选择
}
</script>

<template>
  <div>
    <input
      ref="input"
      type="file"
      multiple
      class="sr-only"
      :accept="ACCEPTED_EXTENSIONS.join(',')"
      :aria-label="`选择文件：${label}`"
      @change="onChange"
    />
    <div
      role="button"
      tabindex="0"
      :aria-label="`${label}。支持 ${ACCEPTED_EXTENSIONS.join('、')}，单个文件不超过 100 MB`"
      :class="
        cn(
          'flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed text-sm transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
          dragging ? 'border-primary bg-primary-soft' : 'border-border text-muted-foreground hover:border-primary/40 hover:bg-primary-soft',
          compact ? 'h-10 px-3' : 'flex-col px-4 py-10',
        )
      "
      @click="input?.click()"
      @keydown.enter.prevent="input?.click()"
      @keydown.space.prevent="input?.click()"
      @dragover.prevent="dragging = true"
      @dragleave.prevent="dragging = false"
      @drop.prevent="onDrop"
    >
      <CloudUpload :size="compact ? 16 : 24" :stroke-width="1.75" class="pointer-events-none" aria-hidden="true" />
      <span :class="compact ? '' : 'text-foreground'">{{ label }}</span>
      <span v-if="!compact" class="text-xs">支持 {{ ACCEPTED_EXTENSIONS.join('、') }}，单个文件不超过 100 MB</span>
    </div>

    <UploadQueueList :tasks="tasks" @retry="retry" @cancel="cancel" @dismiss="dismiss" />
  </div>
</template>
