<script setup lang="ts">
import { TooltipProvider } from 'reka-ui'
import { RouterView, useRoute } from 'vue-router'
import { Toaster } from 'vue-sonner'

const route = useRoute()
</script>

<template>
  <TooltipProvider :delay-duration="250">
    <!-- 按路径重建页面：切换项目时上传队列等状态不会串到另一个项目。
         进场动画直接挂在页面外壳上（见 app.css 的 page-in），不用 Transition——
         系统开启“减少动态效果”时动画事件不触发，旧页面会卸不掉、和新页叠在一起。 -->
    <RouterView :key="route.path" />
    <Toaster position="top-center" :duration="4500" close-button rich-colors />
  </TooltipProvider>
</template>
