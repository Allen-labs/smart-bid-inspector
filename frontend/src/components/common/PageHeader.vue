<script setup lang="ts">
/**
 * 页头：这一屏的主标题 + 一句话说明 + 右侧操作。
 * 层级统一：主标题 26 / 说明 13；区块标题是 15，两者拉开一档。标题上方不放小标签。
 */
defineProps<{ title: string; description?: string }>()
</script>

<template>
  <header class="mb-5 flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
    <div class="min-w-0 flex-1 basis-[320px]">
      <h1 class="text-[26px] leading-tight font-semibold tracking-tight text-foreground">{{ title }}</h1>
      <p v-if="description" class="measure mt-1 text-[13px] leading-6 text-muted-foreground">
        {{ description }}
      </p>
      <!-- 标题下的标签行：阶段、适用范围等 -->
      <div v-if="$slots.meta" class="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <slot name="meta" />
      </div>
    </div>
    <div v-if="$slots.actions" class="no-print flex shrink-0 flex-wrap items-center gap-2">
      <slot name="actions" />
    </div>
  </header>
</template>
