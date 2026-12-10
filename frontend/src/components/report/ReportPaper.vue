<script setup lang="ts">
/**
 * 风险分析报告的“纸”：居中一张可以签发的公文预览。
 * 从上到下：标题与项目、记录单、一、分析摘要、二、线索清单、三、关联图谱、四、未分析事项、复核记录、落款。
 * 打印时只留这张纸，按 A4 出。
 */
import { formatTime } from '@/lib/format'
import type { AnalysisReport } from '@/lib/types/analysis'

import ReportGraphSection from './ReportGraphSection.vue'
import ReportIssueList from './ReportIssueList.vue'
import ReportRecordSheet from './ReportRecordSheet.vue'
import ReportReviews from './ReportReviews.vue'
import ReportSection from './ReportSection.vue'
import ReportSummary from './ReportSummary.vue'
import ReportUnanalysed from './ReportUnanalysed.vue'

defineProps<{ report: AnalysisReport }>()
</script>

<template>
  <article class="report-paper mx-auto w-full max-w-[900px] border border-border bg-card shadow-card">
    <div class="px-6 py-9 sm:px-14 sm:py-12">
      <header class="text-center">
        <h1 class="font-display text-2xl leading-[1.3] font-semibold text-foreground">风险分析报告</h1>
        <p class="mt-3 text-[15px] font-medium text-foreground">{{ report.project.name }}</p>
        <p class="mt-1.5 text-xs text-muted-foreground">
          {{ report.project.procurement_mode }} · 分析时间 <span class="num">{{ formatTime(report.generated_at) }}</span>
        </p>
      </header>

      <div class="mt-9 border-t border-border pt-9">
        <div class="space-y-9">
          <ReportRecordSheet :record="report.record" :summary="report.summary" :grade="report.grade" />

          <ReportSection title="一、分析摘要">
            <ReportSummary :summary="report.summary" :unanalysed="report.unanalysed" :project-id="report.project.id" />
          </ReportSection>

          <ReportSection title="二、线索清单" anchor="report-issues">
            <ReportIssueList :issues="report.issues" :grade="report.grade" />
          </ReportSection>

          <ReportSection title="三、关联图谱">
            <ReportGraphSection :graph="report.graph" />
          </ReportSection>

          <ReportSection title="四、未分析事项" anchor="report-unanalysed">
            <ReportUnanalysed :unanalysed="report.unanalysed" />
          </ReportSection>

          <ReportSection title="复核记录">
            <ReportReviews :reviews="report.reviews" />
          </ReportSection>

          <footer class="border-t border-border pt-5">
            <p class="text-xs leading-relaxed text-muted-foreground">
              本报告只提示风险并建议人工复核，是否构成围标串标，由招标人与监管部门认定。
            </p>
          </footer>
        </div>
      </div>
    </div>
  </article>
</template>

<style scoped>
/* 纸上的表格：发丝格线，打印后线也完整。深一格的线是给打印留的 */
.report-paper :deep(.report-table) {
  border-collapse: collapse;
  font-size: 13px;
  line-height: 1.6;
}
.report-paper :deep(.report-table th),
.report-paper :deep(.report-table td) {
  border: 1px solid var(--line-strong);
  padding: 7px 10px;
  text-align: left;
  vertical-align: top;
}
.report-paper :deep(.report-table th) {
  background: var(--muted);
  font-weight: 500;
  color: var(--muted-foreground);
  white-space: nowrap;
}

/* 打印：只留这张纸，按 A4 出，底色照印（等级标签与示波屏要看得清） */
@media print {
  @page {
    size: A4 portrait;
    margin: 12mm 14mm 16mm;
  }
  .report-paper {
    max-width: none;
    border: 0;
    box-shadow: none;
    print-color-adjust: exact;
    -webkit-print-color-adjust: exact;
  }
  .report-paper > div {
    padding: 0;
  }
}
</style>
