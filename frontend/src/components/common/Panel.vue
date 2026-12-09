<script setup lang="ts">
import type { HTMLAttributes } from 'vue'

import { cn } from '@/lib/utils'

// 面板：白色的机身，发丝边，一档阴影。有标题时带页眉与操作区。
const props = withDefaults(
  defineProps<{
    title?: string
    /** 标题旁的一句话说明 */
    description?: string
    // 无内边距：表格自己贴边
    flush?: boolean
    class?: HTMLAttributes['class']
  }>(),
  { flush: false, class: undefined, description: '' },
)
</script>

<template>
  <section :class="cn('panel', props.class)">
    <header v-if="title || $slots.actions" class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 py-3.5">
      <div class="flex min-w-0 items-baseline gap-3">
        <h2 class="text-[15px] leading-[1.35] font-semibold tracking-[0.01em] text-foreground">{{ title }}</h2>
        <p v-if="description" class="truncate text-xs text-muted-foreground">{{ description }}</p>
      </div>
      <div v-if="$slots.actions" class="flex shrink-0 flex-wrap items-center gap-2">
        <slot name="actions" />
      </div>
    </header>
    <div :class="flush ? '' : 'p-5'">
      <slot />
    </div>
  </section>
</template>
