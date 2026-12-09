<script setup lang="ts">
import { ChevronLeft, ChevronRight } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

// 分页：第几页、共几页。总数与页码都用等宽数字。
const props = defineProps<{ page: number; pageSize: number; total: number; class?: string }>()
const emit = defineEmits<{ change: [page: number] }>()

const pages = () => Math.max(1, Math.ceil(props.total / Math.max(1, props.pageSize)))
</script>

<template>
  <div :class="cn('flex items-center justify-between gap-4 text-sm', props.class)">
    <p class="text-muted-foreground tabular-nums">共 {{ total }} 条 · 第 {{ page }} / {{ pages() }} 页</p>
    <div class="flex items-center gap-1">
      <Button variant="outline" size="sm" :disabled="page <= 1" aria-label="上一页" @click="emit('change', page - 1)">
        <ChevronLeft :size="15" :stroke-width="1.75" />
        上一页
      </Button>
      <Button variant="outline" size="sm" :disabled="page >= pages()" aria-label="下一页" @click="emit('change', page + 1)">
        下一页
        <ChevronRight :size="15" :stroke-width="1.75" />
      </Button>
    </div>
  </div>
</template>
