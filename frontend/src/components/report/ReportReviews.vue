<script setup lang="ts">
/**
 * 复核记录：时间、复核人、结论、理由，按发生顺序排列。
 * 还没有复核时写一句，不画空表。
 */
import ReviewPill from '@/components/report/ReviewPill.vue'
import { formatTime } from '@/lib/format'
import type { AnalysisReport } from '@/lib/types/analysis'

defineProps<{ reviews: AnalysisReport['reviews'] }>()
</script>

<template>
  <div>
    <div v-if="reviews.length" class="overflow-x-auto">
      <table class="report-table w-full min-w-[480px]">
        <thead>
          <tr>
            <th scope="col" class="w-36">时间</th>
            <th scope="col" class="w-24">复核人</th>
            <th scope="col" class="w-24">结论</th>
            <th scope="col">理由</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="log in reviews" :key="log.id">
            <td class="num">{{ formatTime(log.at) }}</td>
            <td>{{ log.reviewer }}</td>
            <td><ReviewPill :verdict="log.verdict" /></td>
            <td class="text-muted-foreground">{{ log.note || '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="text-sm leading-[1.75] text-muted-foreground">
      关联组还没有复核。复核完成后，结论与理由会写进这一节。
    </p>
  </div>
</template>
