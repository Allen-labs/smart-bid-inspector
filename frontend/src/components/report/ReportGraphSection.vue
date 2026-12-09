<script setup lang="ts">
/**
 * 三、关联图谱：一张紧凑的示波屏，下面一行图例说明怎么读。
 */
import RelationGraph from '@/components/viz/RelationGraph.vue'
import type { RelationGraph as RelationGraphData } from '@/lib/types/analysis'

defineProps<{ graph: RelationGraphData }>()
</script>

<template>
  <div>
    <RelationGraph :graph="graph" :height="300" />
    <p class="mt-3 text-xs leading-relaxed text-muted-foreground">
      怎么读：圆点是一家投标人，连线是一组线索，线越粗、线索等级越重；中间的小节点是在两家之间同时出现的人员、报价或历史项目。悬停任意圆点或连线，可以只看这一条关联。
    </p>
  </div>
</template>
