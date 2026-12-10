<script setup lang="ts">
/**
 * 智能体的形象：就是标志的那只慧眼。与标志同族：平时同样游移、眨眼，正在想的时候瞳孔发出扫描波。
 */
import BrandMark from '@/components/brand/BrandMark.vue'

withDefaults(
  defineProps<{
    /** 边长（像素） */
    size?: number
    /** 正在想：瞳孔扫描、搏动 */
    thinking?: boolean
    /** 画在深色底上 */
    onDark?: boolean
    /** 不画底板，只要眼睛 */
    bare?: boolean
  }>(),
  { size: 32, thinking: false, onDark: false, bare: false },
)
</script>

<template>
  <BrandMark compact :size="size" :animate="thinking ? 'working' : 'idle'" :on-dark="onDark" :bare="bare" />
</template>
