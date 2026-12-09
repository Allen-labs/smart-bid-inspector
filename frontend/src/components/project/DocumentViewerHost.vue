<script setup lang="ts">
import { useViewerHost } from '@/components/project/useViewerHost'
import DocumentViewer from '@/components/viewer/DocumentViewer.vue'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'

// 阅读器宿主：页面上任何地方点“查看原文”都会在这里弹出。多个页面同时存在时只有一个真正渲染。
const { isHost } = useViewerHost()
const { open, target } = useDocumentViewer()
</script>

<template>
  <!-- copy-ok：bbox 是接口字段名，不是界面文字 -->
  <DocumentViewer
    v-if="isHost && target"
    v-model:open="open"
    :document-id="target.documentId"
    :url="target.url ?? null"
    :title="target.title"
    :file-name="target.fileName"
    :mime="target.mime ?? null"
    :page="target.page ?? null"
    :bbox="target.bbox ?? null"
    :quote="target.quote ?? null"
    :highlight-color="target.highlightColor ?? null"
  />
</template>
