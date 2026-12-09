<script setup lang="ts">
import { CircleAlert, CircleCheck, CopyPlus, RotateCw, X } from '@lucide/vue'
import { computed } from 'vue'

import { Button } from '@/components/ui/button'
import type { UploadTask } from '@/composables/useUploadQueue'
import { formatBytes } from '@/lib/format'
import { cn } from '@/lib/utils'

// 上传队列：进度、失败重试、取消。成功的条目停留几秒后自己消失，失败的留着等人处理。
const props = withDefaults(defineProps<{ tasks: UploadTask[]; showGroup?: boolean }>(), { showGroup: false })
const emit = defineEmits<{ retry: [id: number]; cancel: [id: number]; dismiss: [id: number] }>()

const counts = computed(() => ({
  active: props.tasks.filter((task) => task.status === 'waiting' || task.status === 'uploading').length,
  failed: props.tasks.filter((task) => task.status === 'failed').length,
}))
</script>

<template>
  <div v-if="tasks.length" class="mt-3">
    <p v-if="counts.active || counts.failed" class="mb-2 text-xs text-muted-foreground">
      <template v-if="counts.active">正在上传 {{ counts.active }} 份</template>
      <template v-if="counts.active && counts.failed"> · </template>
      <template v-if="counts.failed">
        <span class="text-grade-high">{{ counts.failed }} 份没有传成功</span>，可以重试
      </template>
    </p>
    <ul class="space-y-2" aria-live="polite">
      <li v-for="task in tasks" :key="task.id" class="rounded-md border border-border bg-card px-3 py-2 text-[13px]">
        <div class="flex items-center gap-2">
          <CircleCheck v-if="task.status === 'done'" :size="16" :stroke-width="1.75" class="shrink-0 text-grade-ok" aria-hidden="true" />
          <CopyPlus v-else-if="task.status === 'duplicate'" :size="16" :stroke-width="1.75" class="shrink-0 text-grade-suspect" aria-hidden="true" />
          <CircleAlert v-else-if="task.status === 'failed'" :size="16" :stroke-width="1.75" class="shrink-0 text-grade-high" aria-hidden="true" />
          <span
            v-else-if="task.status === 'uploading'"
            class="size-4 shrink-0 animate-spin rounded-full border-2 border-border border-t-primary"
            aria-hidden="true"
          />
          <span v-else class="size-4 shrink-0 rounded-full border-2 border-border" aria-hidden="true" />
          <span v-if="showGroup && task.group" class="shrink-0 text-xs text-muted-foreground">{{ task.group }}</span>
          <span class="min-w-0 flex-1 truncate text-foreground" :title="task.fileName">{{ task.fileName }}</span>
          <span class="shrink-0 text-xs tabular-nums text-muted-foreground">{{ formatBytes(task.size) }}</span>
          <span
            :class="
              cn(
                'shrink-0 text-xs tabular-nums',
                task.status === 'failed' ? 'text-grade-high' : task.status === 'duplicate' ? 'text-grade-suspect' : 'text-muted-foreground',
              )
            "
          >
            {{ task.status === 'uploading' ? `${task.percent}%` : task.message }}
          </span>
          <Button
            v-if="task.status === 'uploading' || task.status === 'waiting'"
            variant="ghost"
            size="icon-sm"
            class="text-muted-foreground"
            title="取消上传"
            :aria-label="`取消上传 ${task.fileName}`"
            @click="emit('cancel', task.id)"
          >
            <X :size="16" :stroke-width="1.75" />
          </Button>
          <Button
            v-if="task.status === 'failed' && task.file"
            variant="ghost"
            size="icon-sm"
            class="text-muted-foreground"
            title="重试"
            :aria-label="`重试上传 ${task.fileName}`"
            @click="emit('retry', task.id)"
          >
            <RotateCw :size="16" :stroke-width="1.75" />
          </Button>
          <Button
            v-if="task.status === 'failed' || task.status === 'cancelled'"
            variant="ghost"
            size="icon-sm"
            class="text-muted-foreground"
            title="移除这条记录"
            :aria-label="`移除 ${task.fileName} 的上传记录`"
            @click="emit('dismiss', task.id)"
          >
            <X :size="16" :stroke-width="1.75" />
          </Button>
        </div>
        <div v-if="task.status === 'uploading'" class="mt-2 h-1 overflow-hidden rounded-full bg-muted">
          <div class="h-1 rounded-full bg-primary transition-[width] duration-150" :style="{ width: `${task.percent}%` }" />
        </div>
      </li>
    </ul>
  </div>
</template>
