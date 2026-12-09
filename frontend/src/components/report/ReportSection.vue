<script setup lang="ts">
/** 报告纸上的一个编号小节：节标题加正文。anchor 用于页内数字条跳转。 */
defineProps<{ title: string; anchor?: string }>()
</script>

<template>
  <section :id="anchor" class="scroll-mt-4">
    <h2 class="text-base leading-[1.35] font-semibold text-foreground">{{ title }}</h2>
    <div class="mt-4">
      <slot />
    </div>
  </section>
</template>
