<script setup lang="ts">
import type { Component } from 'vue'

// 数字：与正文同一套字体的等宽数字，下面一行小字说明。不放图标框，让数字自己说话。
withDefaults(
  defineProps<{ label: string; value: string | number; sub?: string; valueSize?: 'lg' | 'md'; icon?: Component }>(),
  { sub: '', valueSize: 'lg', icon: undefined },
)
</script>

<template>
  <div class="flex min-w-0 flex-col">
    <p class="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
      <component :is="icon" v-if="icon" :size="14" :stroke-width="1.5" class="shrink-0" aria-hidden="true" />
      <span class="truncate">{{ label }}</span>
    </p>
    <p
      class="mt-2 font-semibold text-foreground tabular-nums"
      :class="valueSize === 'lg' ? 'text-[32px] leading-none' : 'text-xl leading-[1.2]'"
    >
      {{ value }}
    </p>
    <p class="mt-2 truncate text-xs text-muted-foreground" :title="sub">{{ sub }}</p>
  </div>
</template>
