<script setup lang="ts">
/**
 * 页头：这一屏的主标题 + 一句话说明 + 右侧操作，一行放得下就不换行。
 * 全站的页面标题只在这里出现（顶栏只放面包屑）。层级：主标题 24 / 区块标题 15 / 正文 14 / 辅助 12。
 * 标题上方不放小标签，标题下不加装饰线。
 */
defineProps<{ title: string; description?: string }>()
</script>

<template>
  <header class="mb-4 flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
    <div class="min-w-0 flex-1 basis-[320px]">
      <h1 class="font-display text-[26px] leading-[1.25] font-semibold tracking-[0] text-foreground">{{ title }}</h1>
      <p v-if="description" class="measure mt-1.5 text-[13px] leading-6 text-muted-foreground">
        {{ description }}
      </p>
      <!-- 标题下的标签行：阶段、适用范围等 -->
      <div v-if="$slots.meta" class="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <slot name="meta" />
      </div>
    </div>
    <div v-if="$slots.actions" class="no-print flex shrink-0 flex-wrap items-center gap-2 pt-0.5">
      <slot name="actions" />
    </div>
  </header>
</template>
