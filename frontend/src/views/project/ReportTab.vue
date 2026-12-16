<script setup lang="ts">
/**
 * 项目的报告页：风险分析报告怎么成稿、怎么签发。
 * 居中一张公文纸，按四段结构排（检查摘要、问题清单、关联图谱、未分析事项），另附记录单与复核记录；
 * 操作条上导出 Word（成稿）与 Excel（线索清单）、打印。还有关联组没有复核时，提示先去分析页复核。
 */
import { ChevronLeft, FileSpreadsheet, FileText, LoaderCircle, Printer, ScanSearch } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import ReportPaper from '@/components/report/ReportPaper.vue'
import { Alert } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useExportReport, useProgress, useReport } from '@/composables/useData'
import { errorText } from '@/lib/api'

const props = defineProps<{ projectId: string }>()

const report = useReport(() => props.projectId)
const progress = useProgress(() => props.projectId)
const exportReport = useExportReport(() => props.projectId)

/** 还没有完成过任何分析不是出错：给“去分析”的入口 */
const notReady = computed(() => {
  const error = report.error.value
  return error instanceof Error && error.message.includes('还没有完成过的分析')
})

/** 重新分析进行中：上一回的成稿照常显示，提示一句 */
const running = computed(() => Boolean(progress.data.value))

/** 待复核按线索计数：正式 JSON 与完整分析同时存在时，也不能退化成关联组数。 */
const pendingCount = computed(() => {
  const current = report.data.value
  if (!current) return 0
  if (current.clues?.length) return current.clues.filter((clue) => clue.review_status === 'pending').length
  return current.issues.flatMap((issue) => issue.clues).filter((clue) => current.issues.some((issue) => issue.review_status === 'pending' && issue.clues.some((item) => item.id === clue.id))).length
})

const exporting = computed(() => exportReport.isPending.value)
const TOC = [
  { href: '#rp-summary', label: '分析摘要' },
  { href: '#rp-clues', label: '线索清单' },
  { href: '#rp-relations', label: '关联图谱' },
  { href: '#rp-unanalysed', label: '未分析事项' },
  { href: '#review', label: '复核记录' },
]

function exportAs(format: 'docx' | 'xlsx' | 'pdf') {
  exportReport.mutate(
    { runId: report.data.value?.run_id, format },
    {
      onSuccess: () =>
        toast.success(
          format === 'docx' ? '已导出 Word：风险分析报告' : format === 'xlsx' ? '已导出 Excel：线索清单' : '已导出 PDF：风险分析报告',
        ),
      onError: (reason) => toast.error(errorText(reason)),
    },
  )
}

/** 调浏览器的打印：打印样式只留这张纸 */
function printReport() {
  window.print()
}
</script>

<template>
  <div class="report-stage">
    <!-- 骨架：按纸的样子占位 -->
    <div v-if="report.isPending.value" class="mx-auto w-full max-w-[1080px]">
      <div class="panel px-6 py-9 sm:px-14 sm:py-12">
        <div class="space-y-8">
          <div class="space-y-3 text-center">
            <Skeleton class="mx-auto h-7 w-56" />
            <Skeleton class="mx-auto h-5 w-80 max-w-full" />
            <Skeleton class="mx-auto h-4 w-64 max-w-full" />
          </div>
          <Skeleton class="h-20 w-full" />
          <div class="space-y-3">
            <Skeleton class="h-5 w-36" />
            <Skeleton class="h-24 w-full" />
            <Skeleton class="h-16 w-full" />
          </div>
          <div class="space-y-3">
            <Skeleton class="h-5 w-36" />
            <Skeleton class="h-64 w-full" />
          </div>
          <Skeleton class="h-[300px] w-full" />
        </div>
      </div>
    </div>

    <!-- 还没有完成过任何分析：给“去分析”的入口 -->
    <EmptyState
      v-else-if="notReady && !running"
      :icon="ScanSearch"
      title="暂无可成稿的分析"
      description="报告取自最近一次完成的分析；完成分析后，此处自动成稿为风险分析报告，可导出 Word 与 Excel。"
    >
      <Button as-child>
        <RouterLink :to="`/projects/${props.projectId}/analysis`">去分析</RouterLink>
      </Button>
    </EmptyState>

    <!-- 分析进行中：完成后出报告，不用进度条占满页面 -->
    <div v-else-if="notReady && running" class="panel mx-auto max-w-[560px] px-6 py-10 text-center">
      <div class="flex size-10 items-center justify-center rounded-full bg-primary-soft text-primary">
        <LoaderCircle :size="20" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
      </div>
      <p class="mt-3.5 text-[15px] font-medium">分析进行中，完成后出报告</p>
      <p class="mt-1.5 text-sm leading-[1.65] text-muted-foreground">七步分析完成后，这里自动成稿；分析过程与结论可先在分析页查看。</p>
      <Button variant="outline" size="sm" as-child class="mt-5">
        <RouterLink :to="`/projects/${props.projectId}/analysis`">前往分析页</RouterLink>
      </Button>
    </div>

    <!-- 取数出错：先说发生了什么，带重试 -->
    <ErrorNotice v-else-if="report.error.value" :error="report.error.value" @retry="report.refetch()" />

    <template v-else-if="report.data.value">
      <!-- 操作条：纸的上方，打印时整条不留 -->
      <div class="no-print mx-auto flex w-full max-w-[1080px] flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <RouterLink
          :to="`/projects/${props.projectId}/analysis`"
          class="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-3 py-1.5 text-[13px] font-medium text-foreground transition-colors duration-150 hover:border-primary hover:text-primary"
        >
          <ChevronLeft :size="14" :stroke-width="1.75" aria-hidden="true" />
          返回分析
        </RouterLink>
        <span class="text-xs text-muted-foreground">
          <template v-if="pendingCount > 0">还有 {{ pendingCount }} 条线索待复核，复核后再签发</template>
          <template v-else>按这份成稿导出、打印或存档</template>
        </span>

        <nav class="hidden items-center gap-1 xl:flex" aria-label="报告目录">
          <a v-for="item in TOC" :key="item.href" :href="item.href" class="rounded-md px-2 py-1 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground">{{ item.label }}</a>
        </nav>
        <div class="ml-auto flex flex-wrap items-center gap-2">
          <Button size="sm" :disabled="exporting" @click="exportAs('docx')">
            <LoaderCircle v-if="exporting" :size="15" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <FileText v-else :size="15" :stroke-width="1.75" aria-hidden="true" />
            导出 Word
          </Button>
          <Button variant="outline" size="sm" :disabled="exporting" @click="exportAs('xlsx')">
            <FileSpreadsheet :size="15" :stroke-width="1.75" aria-hidden="true" />
            导出 Excel
          </Button>
          <Button variant="outline" size="sm" :disabled="exporting" @click="exportAs('pdf')">
            <FileText :size="15" :stroke-width="1.75" aria-hidden="true" />
            导出 PDF
          </Button>
          <Button variant="outline" size="sm" @click="printReport">
            <Printer :size="15" :stroke-width="1.75" aria-hidden="true" />
            打印
          </Button>
        </div>
      </div>

      <!-- 重新分析进行中：上一回的成稿照常显示 -->
      <Alert v-if="running" tone="info" class="no-print mx-auto mt-3 w-full max-w-[1080px]">
        <span class="inline-flex items-center gap-2">
          <LoaderCircle :size="15" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
          分析进行中，完成后出报告。现在看到的是最近一次完成的分析。
        </span>
      </Alert>

      <div>
        <ReportPaper :report="report.data.value" />
      </div>
    </template>
  </div>
</template>
