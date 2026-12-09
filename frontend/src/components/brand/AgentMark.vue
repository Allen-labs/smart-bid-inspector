<script setup lang="ts">
/**
 * 智能体的形象：就是标志的那只慧眼。与标志同族，区别只在工作时瞳孔发出扫描波、眼睛眨动。
 */
import BrandMark from '@/components/brand/BrandMark.vue'

withDefaults(
  defineProps<{
    /** 边长（像素） */
    size?: number
    /** 正在想：瞳孔扫描、眨眼 */
    thinking?: boolean
    /** 画在深色底上 */
    onDark?: boolean
  }>(),
  { size: 32, thinking: false, onDark: false },
)
</script>

<template>
  <BrandMark compact :size="size" :animate="thinking ? 'working' : 'never'" :on-dark="onDark" />
</template>
