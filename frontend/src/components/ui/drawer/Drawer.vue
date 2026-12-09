<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { cn } from 'cn'
import { DialogClose, DialogContent, DialogDescription, DialogOverlay, DialogPortal, DialogRoot, DialogTitle } from 'reka-ui'
import { X } from '@lucide/vue'

// 抽屉：从右侧滑出的侧栏，用于详情与配置。任务需要保护焦点时才用；普通的就地展开不要用抽屉。
defineProps<{ title: string; description?: string; class?: HTMLAttributes['class'] }>()
const open = defineModel<boolean>('open', { required: true })
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogOverlay class="fixed inset-0 z-50 bg-slate-900/30 transition-opacity duration-150" />
      <DialogContent
        :class="
          cn(
            'fixed inset-y-0 right-0 z-50 flex w-full max-w-[520px] flex-col border-l border-border bg-card shadow-popover outline-none',
            'data-[state=open]:animate-in data-[state=open]:slide-in-from-right data-[state=closed]:animate-out data-[state=closed]:slide-out-to-right duration-200',
            $props.class,
          )
        "
      >
        <header class="flex shrink-0 items-start justify-between gap-4 border-b border-border px-5 py-4">
          <div class="min-w-0">
            <DialogTitle class="text-[15px] font-semibold text-foreground">{{ title }}</DialogTitle>
            <DialogDescription v-if="description" class="mt-0.5 text-xs text-muted-foreground">{{ description }}</DialogDescription>
          </div>
          <DialogClose class="rounded-md p-1 text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground" aria-label="关闭">
            <X :size="16" :stroke-width="1.75" />
          </DialogClose>
        </header>
        <div class="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          <slot />
        </div>
        <footer v-if="$slots.footer" class="flex shrink-0 items-center justify-end gap-2 border-t border-border px-5 py-3">
          <slot name="footer" />
        </footer>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
