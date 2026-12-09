<script setup lang="ts">
/**
 * 智能体的边界：能查什么、不能改什么，两栏并排。
 */
import { Ban, Compass } from '@lucide/vue'

defineProps<{ can: string[]; cannot: string[] }>()
</script>

<template>
  <div class="grid grid-cols-1 gap-6 p-5 pt-4 md:grid-cols-2 md:gap-8">
    <div>
      <h3 class="flex items-center gap-2 text-sm font-semibold text-foreground">
        <Compass class="size-4 text-grade-ok" :stroke-width="1.75" aria-hidden="true" />
        能查什么
      </h3>
      <ul class="mt-3 space-y-2.5">
        <li v-for="item in can" :key="item" class="flex items-start gap-2.5 text-[13px] leading-[1.7] text-foreground">
          <span class="mt-[7px] size-1.5 shrink-0 rounded-full bg-grade-ok-solid" aria-hidden="true" />
          {{ item }}
        </li>
      </ul>
    </div>
    <div>
      <h3 class="flex items-center gap-2 text-sm font-semibold text-foreground">
        <Ban class="size-4 text-muted-foreground" :stroke-width="1.75" aria-hidden="true" />
        不能改什么
      </h3>
      <ul class="mt-3 space-y-2.5">
        <li v-for="item in cannot" :key="item" class="flex items-start gap-2.5 text-[13px] leading-[1.7] text-foreground">
          <span class="mt-[7px] size-1.5 shrink-0 rounded-full bg-foreground-3" aria-hidden="true" />
          {{ item }}
        </li>
      </ul>
    </div>
  </div>
</template>
