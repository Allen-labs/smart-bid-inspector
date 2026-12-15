<script setup lang="ts">
/**
 * 通用 G2 图表：一个容器，按 spec 渲染。
 * G2 按需加载：只有图表真正要显示时才拉取，不拖慢总览首屏。
 * 数据为空时由调用方决定显示空态，这里不画空框。
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    /** G2 v5 完整 spec（type / data / encode / scale / axis / style …） */
    spec: Record<string, unknown>
    /** 容器高度（像素） */
    height?: number
  }>(),
  { height: 240 },
)

const host = ref<HTMLDivElement | null>(null)
let chart: { options: (spec: unknown) => void; render: () => void; destroy: () => void } | null = null
let loading = false
let disposed = false

async function ensureChart() {
  if (chart || loading || !host.value) return
  loading = true
  try {
    const { Chart } = await import('@antv/g2')
    if (disposed || !host.value) return
    chart = new Chart({ container: host.value, autoFit: true, theme: 'classic', padding: 'auto' })
  } catch {
    // 图表库加载失败不影响页面其余部分
  } finally {
    loading = false
  }
}

async function render() {
  await ensureChart()
  if (!chart) return
  chart.options(props.spec)
  chart.render()
}

onMounted(render)
watch(() => props.spec, render, { deep: true })
onBeforeUnmount(() => {
  disposed = true
  chart?.destroy()
  chart = null
})
</script>

<template>
  <div ref="host" :style="{ height: `${props.height}px` }" />
</template>
