<script setup lang="ts">
/**
 * 招标文件体检的抽屉：从材料页的招标文件旁打开。
 * 体检提取招标文件的要求，找出把本可以参与的投标人挡在门外的条款，按七类情形分组给出改法与依据。
 * 内置项目约两三秒出结果；真实项目调现有接口，大文件要等几分钟。
 */
import { CheckCircle2, FileSearch, FileText, Gavel, LoaderCircle, Quote, RefreshCw, ScanSearch } from '@lucide/vue'
import { computed, ref } from 'vue'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import { Button } from '@/components/ui/button'
import Drawer from '@/components/ui/drawer/Drawer.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'
import { errorText } from '@/lib/api'
import { TENDER_CATEGORIES } from '@/lib/grades'
import { useRunTenderCheck, useTenderCheck } from '@/composables/useData'
import type { TenderGrade, TenderIssue } from '@/lib/types/analysis'

const props = defineProps<{ projectId: string }>()
const open = defineModel<boolean>('open', { required: true })

const check = useTenderCheck(() => props.projectId)
const run = useRunTenderCheck(() => props.projectId)
const runError = ref('')

const viewer = useDocumentViewer()

/** 体检摘录点开原文：真实项目有材料 id，直接跳到那一页；内置项目没有原件，不给按钮 */
function openIssueInViewer(issue: TenderIssue) {
  if (!issue.document_id) return
  viewer.show({
    documentId: issue.document_id,
    title: issue.file_name ?? '招标文件',
    fileName: issue.file_name ?? '',
    page: issue.page_no || null,
    quote: issue.quote,
  })
}

async function start() {
  runError.value = ''
  try {
    await run.mutateAsync()
  } catch (error) {
    runError.value = errorText(error)
  }
}

const issues = computed(() => check.data.value?.issues ?? [])
/** 按七类情形分组，类的顺序按规则包编号 */
const grouped = computed(() =>
  TENDER_CATEGORIES.map(({ key, name }) => ({
    key,
    name,
    items: issues.value.filter((issue) => issue.category === key),
  })).filter((group) => group.items.length),
)

/** 体检结论的三档配色，和风险等级的家族对应 */
const gradeTone: Record<TenderGrade, string> = {
  重点关注: 'border-grade-high-border bg-grade-high-bg text-grade-high',
  疑似风险: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  未发现异常: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
}
const issueBadge = (issue: TenderIssue) => gradeTone[issue.grade] ?? gradeTone[('疑似风险') as TenderGrade]
</script>

<template>
  <Drawer
    v-model:open="open"
    title="招标文件体检"
    description="识别限制公平竞争的条款，按七类情形给出改法与法规依据"
    class="max-w-[720px]"
  >
    <!-- 加载骨架 -->
    <div v-if="check.isLoading.value" class="space-y-3">
      <Skeleton class="h-16 w-full" />
      <Skeleton class="h-24 w-full" />
      <Skeleton class="h-24 w-full" />
    </div>

    <div v-else-if="check.isError.value">
      <ErrorNotice :error="check.error.value" @retry="() => check.refetch()" />
    </div>

    <!-- 还没有体检过 -->
    <div v-else-if="check.data.value?.status === 'never'" class="py-4">
      <EmptyState
        :icon="ScanSearch"
        title="还没有体检过"
        description="体检先提取招标文件里的资格、业绩、评分等要求，再按七类情形逐条比对：设置市场壁垒、限定行业与业绩范围、设置规模与财务门槛、限定所有制与组织形式、指定品牌与特定产品、评分标准设置不当、其他排斥与限制。每条问题给原文摘录、页码、修改建议与依据的法规。"
      >
        <Button size="lg" :disabled="run.isPending.value" @click="start">
          <LoaderCircle v-if="run.isPending.value" :size="16" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
          <ScanSearch v-else :size="16" :stroke-width="1.75" aria-hidden="true" />
          {{ run.isPending.value ? '正在开始…' : '开始体检' }}
        </Button>
      </EmptyState>
      <p v-if="runError" role="alert" class="mt-3 rounded-md border border-grade-high-border bg-grade-high-bg px-3 py-2 text-sm text-grade-high">
        {{ runError }}
      </p>
    </div>

    <!-- 体检中 -->
    <div v-else-if="check.data.value?.status === 'running'" class="py-6" role="status" aria-live="polite">
      <div class="flex flex-col items-center text-center">
        <span class="flex size-10 items-center justify-center rounded-full bg-primary-soft text-primary">
          <LoaderCircle :size="20" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
        </span>
        <p class="mt-3.5 text-[15px] font-medium text-foreground">正在体检</p>
        <p class="mt-1.5 max-w-[420px] text-sm leading-[1.65] text-muted-foreground">
          先提取招标文件的要求，再逐条比对七类情形。内置项目约需两三秒；真实招标文件常有两三百页，需等待数分钟。抽屉可保持打开，完成后自动显示结果。
        </p>
      </div>
    </div>

    <!-- 体检完成 -->
    <template v-else-if="check.data.value?.status === 'done'">
      <div class="grid grid-cols-2 gap-3">
        <div class="rounded-panel border border-border px-4 py-3">
          <p class="flex items-center gap-1.5 text-xs text-muted-foreground">
            <FileText :size="14" :stroke-width="1.75" aria-hidden="true" />
            已查条款
          </p>
          <p class="mt-1.5 text-kpi text-foreground tabular-nums">{{ check.data.value.requirement_count }}</p>
          <p class="mt-1 text-xs text-muted-foreground">条，来自招标文件的资格、业绩、评分等条款</p>
        </div>
        <div class="rounded-panel border border-border px-4 py-3">
          <p class="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Gavel :size="14" :stroke-width="1.75" aria-hidden="true" />
            发现的问题
          </p>
          <p
            :class="['mt-1.5 text-kpi tabular-nums', issues.length ? 'text-grade-high' : 'text-grade-ok']"
          >
            {{ issues.length }}
          </p>
          <p class="mt-1 text-xs text-muted-foreground">
            {{ issues.length ? '条，按七类情形分组列在下面' : '条，七类情形里都没有命中' }}
          </p>
        </div>
      </div>
      <p class="mt-2 text-xs text-muted-foreground">
        体检时间 {{ check.data.value.checked_at ? new Date(check.data.value.checked_at).toLocaleString('zh-CN', { hour12: false }) : '—' }}
      </p>

      <div v-if="grouped.length" class="mt-5 space-y-6">
        <section v-for="group in grouped" :key="group.key" :aria-labelledby="`tender-cat-${group.key}`">
          <div class="flex items-baseline justify-between gap-3 border-b border-border pb-2">
            <h3 :id="`tender-cat-${group.key}`" class="text-[15px] font-semibold text-foreground">{{ group.name }}</h3>
            <span class="text-xs text-muted-foreground tabular-nums">{{ group.items.length }} 条</span>
          </div>
          <ul class="divide-y divide-border">
            <li v-for="issue in group.items" :key="issue.id" class="py-4">
              <div class="flex flex-wrap items-start justify-between gap-x-4 gap-y-1.5">
                <p class="min-w-0 flex-1 text-sm font-medium text-foreground">{{ issue.title }}</p>
                <span :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', issueBadge(issue)]">
                  <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                  {{ issue.grade }}
                </span>
              </div>
              <blockquote class="mt-2.5 flex gap-2 rounded-sm bg-muted px-3 py-2.5">
                <Quote :size="14" :stroke-width="1.75" class="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                <div class="min-w-0 flex-1">
                  <p class="text-[13px] leading-[1.7] text-foreground">{{ issue.quote }}</p>
                  <div class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                    <p v-if="issue.page_no" class="text-xs tabular-nums text-muted-foreground">第 {{ issue.page_no }} 页</p>
                    <button
                      v-if="issue.document_id"
                      type="button"
                      class="inline-flex items-center gap-1 text-xs text-primary underline-offset-4 hover:underline"
                      @click="openIssueInViewer(issue)"
                    >
                      <FileSearch :size="12" :stroke-width="1.75" aria-hidden="true" />
                      在原文里看这一段
                    </button>
                  </div>
                </div>
              </blockquote>
              <dl class="mt-3 space-y-2 text-[13px] leading-[1.65]">
                <div class="flex gap-2">
                  <dt class="shrink-0 font-medium text-foreground">改法</dt>
                  <dd class="min-w-0 text-muted-foreground">{{ issue.suggestion }}</dd>
                </div>
                <div class="flex gap-2">
                  <dt class="shrink-0 font-medium text-foreground">依据</dt>
                  <dd class="min-w-0 text-muted-foreground">{{ issue.basis }}</dd>
                </div>
              </dl>
            </li>
          </ul>
        </section>
      </div>

      <div v-else class="mt-6">
        <EmptyState
          :icon="CheckCircle2"
          title="没有发现问题"
          description="七类排斥与限制情形在已提取的要求里都没有命中。招标文件仍可能有不合理条款，评标时的投诉与答疑记录也值得留意。"
        />
      </div>

      <div class="mt-6 flex items-center justify-between gap-3 border-t border-border pt-4">
        <p class="text-xs leading-[1.6] text-muted-foreground">体检是辅助功能，结论供修改招标文件参考；风险分析不采用这里的等级。</p>
        <Button variant="outline" size="sm" :disabled="run.isPending.value" @click="start">
          <RefreshCw :size="14" :stroke-width="1.75" aria-hidden="true" />
          重新体检
        </Button>
      </div>
      <p v-if="runError" role="alert" class="mt-3 rounded-md border border-grade-high-border bg-grade-high-bg px-3 py-2 text-sm text-grade-high">
        {{ runError }}
      </p>
    </template>

    <!-- 兜底：状态取不到 -->
    <div v-else class="py-6 text-center text-sm text-muted-foreground">还没有体检记录。</div>
  </Drawer>
</template>
