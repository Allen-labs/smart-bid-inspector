<script setup lang="ts">
/**
 * 关键数字：进入时从 0 滚到目标值，约 900 毫秒，先快后慢。
 * 数字变化时从当前值滚到新值。系统要求减少动态效果时直接显示结果。
 */
import { onMounted, ref, watch } from 'vue'

const props = withDefaults(defineProps<{ value: number; duration?: number; decimals?: number }>(), { duration: 900, decimals: 0 })

const shown = ref(0)
let frame = 0
const reduce = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

function roll(target: number) {
  cancelAnimationFrame(frame)
  const from = shown.value
  if (reduce() || from === target) {
    shown.value = target
    return
  }
  const start = performance.now()
  const tick = (now: number) => {
    const progress = Math.min(1, (now - start) / props.duration)
    const eased = 1 - Math.pow(1 - progress, 4)
    shown.value = from + (target - from) * eased
    if (progress < 1) frame = requestAnimationFrame(tick)
  }
  frame = requestAnimationFrame(tick)
}

onMounted(() => roll(props.value))
watch(() => props.value, (value) => roll(value))

const format = (value: number) => new Intl.NumberFormat('zh-CN', { minimumFractionDigits: props.decimals, maximumFractionDigits: props.decimals }).format(value)
</script>

<template>
  <span class="num" data-count-up>{{ format(shown) }}</span>
</template>
