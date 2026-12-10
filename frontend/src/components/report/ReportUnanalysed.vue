<script setup lang="ts">
/**
 * 四、未分析事项：哪些特征这次没有分析到，原因是什么、怎么补。
 */
import { CATEGORY_NAME } from '@/lib/grades'
import type { AnalysisReport } from '@/lib/types/analysis'

defineProps<{ unanalysed: AnalysisReport['unanalysed'] }>()
</script>

<template>
  <div>
    <div v-if="unanalysed.length" class="overflow-x-auto">
      <table class="report-table w-full min-w-[480px]">
        <thead>
          <tr>
            <th scope="col" class="w-36">特征</th>
            <th scope="col">没有分析的原因</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in unanalysed" :key="item.category">
            <td class="font-medium">{{ CATEGORY_NAME[item.category] }}</td>
            <td class="text-muted-foreground">{{ item.reason }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="text-sm leading-[1.75] text-muted-foreground">八项特征都已分析，这次没有未分析事项。</p>
  </div>
</template>
