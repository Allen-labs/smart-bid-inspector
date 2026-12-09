<script setup lang="ts">
import type { Component } from 'vue'

// 空态：说清这里该有什么，给一个下一步动作。不加边框和插画，留白本身就是提示。
defineProps<{ icon: Component; title: string; description?: string }>()
</script>

<template>
  <div class="flex flex-col items-center justify-center px-6 py-12 text-center">
    <div class="flex size-10 items-center justify-center rounded-full bg-muted text-muted-foreground">
      <component :is="icon" :size="20" :stroke-width="1.75" aria-hidden="true" />
    </div>
    <p class="mt-3.5 text-[15px] leading-[1.4] font-medium text-foreground">{{ title }}</p>
    <p v-if="description" class="mt-1.5 max-w-[480px] text-sm leading-[1.65] text-muted-foreground">
      {{ description }}
    </p>
    <div v-if="$slots.default" class="mt-5 flex flex-wrap items-center justify-center gap-2">
      <slot />
    </div>
  </div>
</template>
