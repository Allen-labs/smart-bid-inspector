<script setup lang="ts">
/**
 * 智能体的形象：与标志同族的双页图形。
 * 平时静止；只有“正在想”时才出现一道扫描线，用完即止，不做常驻动画。
 */
import BrandMark from '@/components/brand/BrandMark.vue'

withDefaults(
  defineProps<{
    /** 边长（像素） */
    size?: number
    /** 正在想：双页上掠过一道扫描线 */
    thinking?: boolean
    /** 画在深色底上 */
    onDark?: boolean
    /** 不画底板，只要图形 */
    bare?: boolean
  }>(),
  { size: 32, thinking: false, onDark: false, bare: false },
)
</script>

<template>
  <BrandMark compact :size="size" :animate="thinking ? 'working' : 'never'" :on-dark="onDark" :bare="bare" />
</template>
