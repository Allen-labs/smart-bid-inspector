<script setup lang="ts">
/**
 * 报告的记录单：经办人、复核人、日期、投标人数、材料份数、风险等级。
 * 一张发丝格线的小表，签发时照着这一块填写与核对。
 */
import GradeBadge from '@/components/common/GradeBadge.vue'
import { formatTime } from '@/lib/format'
import type { AnalysisReport, RiskGrade } from '@/lib/types/analysis'

defineProps<{
  record: AnalysisReport['record']
  summary: AnalysisReport['summary']
  grade: RiskGrade
}>()
</script>

<template>
  <table class="report-table w-full">
    <tbody>
      <tr>
        <th scope="row">经办人</th>
        <td>{{ record.operator || '—' }}</td>
        <th scope="row">复核人</th>
        <td>{{ record.reviewer ?? '—' }}</td>
        <th scope="row">日期</th>
        <td class="num">{{ record.date ? formatTime(record.date, false) : '—' }}</td>
      </tr>
      <tr>
        <th scope="row">投标人数</th>
        <td class="num">{{ summary.bidder_count }} 家</td>
        <th scope="row">材料份数</th>
        <td class="num">{{ summary.document_count }} 份</td>
        <th scope="row">风险等级</th>
        <td><GradeBadge :grade="grade" /></td>
      </tr>
    </tbody>
  </table>
</template>
