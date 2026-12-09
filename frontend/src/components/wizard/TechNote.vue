<script setup lang="ts">
// 技术说明：启动命令、路径、网址只放在这里，正文只写业务做法。默认折叠。
withDefaults(defineProps<{ title?: string }>(), { title: '技术说明' })
</script>

<template>
  <details class="w-full max-w-[560px] rounded-md border border-border bg-muted px-3 py-2 text-left text-xs text-muted-foreground">
    <summary class="cursor-pointer font-medium text-foreground select-none">{{ title }}</summary>
    <div class="mt-2 space-y-1 leading-[1.7]">
      <slot />
    </div>
  </details>
</template>
