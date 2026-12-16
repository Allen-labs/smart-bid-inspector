<script setup lang="ts">
/** 标前：结论 → 按问题大类渐进披露的条款 → 覆盖与过程；复核后进入下一条。 */
import { FileSearch } from '@lucide/vue'
import { computed, ref, watch } from 'vue'

import AnalysisBottom from '@/components/analysis/AnalysisBottom.vue'
import CapabilityLine from '@/components/analysis/CapabilityLine.vue'
import CaseConclusion from '@/components/analysis/CaseConclusion.vue'
import IssueDrawer from '@/components/analysis/IssueDrawer.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradePill from '@/components/common/GradePill.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useReviewTenderIssue } from '@/composables/useData'
import { runsApi } from '@/lib/api/inspection'
import { categoryLabel } from '@/lib/grades'
import type { CategoryCoverage, ReviewVerdict, TenderCheckResult, TenderIssue } from '@/lib/types/analysis'
import type { TraceLink, TraceStep } from '@/lib/types/trace'

const props = defineProps<{
  projectId: string
  check: TenderCheckResult | null
  loading: boolean
  error: unknown
  canReview: boolean
  historical: boolean
  starting?: boolean
  focusIssueId?: string | null
  links?: TraceLink[] | null
  traceSteps?: TraceStep[] | null
  traceLoading?: boolean
  traceError?: unknown
}>()
const emit = defineEmits<{ ask: []; trace: []; run: []; retry: []; retryTrace: [] }>()

const issues = computed(() => props.check?.issues ?? [])
const pendingIssues = computed(() => issues.value.filter((issue) => issue.clue?.review.verdict === 'pending'))

const stats = computed(() => [
  { label: '招标文件', value: issues.value.length ? new Set(issues.value.map((issue) => issue.file_name).filter(Boolean)).size || 1 : 0 },
  { label: '线索', value: issues.value.length },
  { label: '问题类别', value: new Set(issues.value.map((issue) => issue.category)).size },
  { label: '待复核', value: pendingIssues.value.length },
])

const REVIEW_LABEL: Record<string, string> = { pending: '待复核', confirmed: '已确认', excluded: '已排除', to_verify: '待核' }
const VERDICT_LABEL: Record<string, string> = { 支持: '支持', 推翻: '削弱', 存疑: '不足以判断' }
const ABOUT: Record<string, string> = {
  A1: '是否直接或变相对外地企业进入本地市场设置阻碍',
  A2: '是否限定投标人所在行业或限制其他行业参与竞争',
  A3: '是否设置规模、财务、业绩等不合理限制',
  A4: '是否非法限定投标人的所有制或组织形式',
  A5: '是否指向、限定或指定特定投标人、特定产品',
  A6: '是否设置与项目实施不必要或无关的评审标准',
  A7: '是否以其他不合理条件限制或排斥潜在投标人',
}

const groups = computed(() => {
  const map = new Map<string, { key: string; name: string; about: string; items: Array<{ issue: TenderIssue; n: number }> }>()
  issues.value.forEach((issue, index) => {
    const key = issue.category
    const entry = map.get(key) ?? { key, name: categoryLabel(key), about: ABOUT[key] ?? '', items: [] }
    entry.items.push({ issue, n: index + 1 })
    map.set(key, entry)
  })
  return [...map.values()].sort((a, b) => b.items.length - a.items.length)
})

const drawerOpen = ref(false)
const focusId = ref<string | null>(null)
const focusIssue = computed(() => issues.value.find((issue) => issue.id === focusId.value) ?? null)
function openIssue(issueId: string) {
  focusId.value = issueId
  drawerOpen.value = true
}
function openNextPending() {
  if (props.historical) return
  const next = pendingIssues.value[0]
  if (next) openIssue(next.id)
}

watch(
  [() => props.focusIssueId, issues],
  ([id]) => {
    if (id && issues.value.some((issue) => issue.id === id)) openIssue(id)
  },
  { immediate: true },
)
const focusedVerdict = computed(() => focusIssue.value?.clue?.review.verdict ?? null)
watch(focusedVerdict, (now, before) => {
  if (!drawerOpen.value || props.historical || before !== 'pending' || now === 'pending') return
  const next = pendingIssues.value[0]
  if (next) focusId.value = next.id
  else drawerOpen.value = false
})

const { mutate: review, isPending: reviewing } = useReviewTenderIssue(() => props.projectId)
function exportReport() {
  const runId = props.check?.run_id
  if (!runId) return
  const anchor = document.createElement('a')
  anchor.href = runsApi.reportUrl(runId, 'docx')
  anchor.rel = 'noopener'
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
}

const coverageRows = computed<CategoryCoverage[]>(() => {
  const count = (key: string) => issues.value.filter((issue) => issue.category === key).length
  return ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7'].map((key) => ({
    key: key as CategoryCoverage['key'],
    status: 'analysed' as const,
    hits: count(key),
    missing: null,
    how: null,
  }))
})
</script>

<template>
  <div class="flex min-w-0 flex-col" data-pre-stage>
    <ErrorNotice v-if="error && !check" :error="error" @retry="emit('retry')" />

    <div v-else-if="loading && !check" class="flex flex-col gap-4" aria-hidden="true">
      <Skeleton class="h-40 w-full" />
      <Skeleton class="h-20 w-full" />
      <Skeleton class="h-72 w-full" />
    </div>

    <section v-else-if="!check || check.status === 'never'" class="panel">
      <EmptyState
        :icon="FileSearch"
        title="还没有分析过招标文件"
        description="分析会提取资格条件、采购需求、技术参数与评审规则，按七类问题给出条款、原文位置、修改建议与法规依据。"
      >
        <Button :disabled="starting" @click="emit('run')">{{ starting ? '正在启动…' : '开始分析' }}</Button>
      </EmptyState>
    </section>

    <section v-else-if="check.status === 'running'" class="panel p-5">
      <div class="flex flex-col gap-3" role="status" aria-live="polite">
        <h2 class="text-[15px] font-semibold">分析进行中</h2>
        <p class="text-[13px] text-muted-foreground">正在提取招标文件的条款并逐条比对；完成后自动显示结论。</p>
        <Skeleton class="h-24 w-full" />
        <Skeleton class="h-32 w-full" />
      </div>
    </section>

    <template v-else>
      <CaseConclusion
        :grade="check.grade ?? null"
        caption="标前项目风险等级"
        :headline="check.conclusion ?? ''"
        :basis="check.rating_reason ?? ''"
        :stats="stats"
        :synthesis="check.synthesis"
      />

      <section class="panel clues-panel">
        <header class="panel-h">
          <div class="min-w-0">
            <h2>标前线索清单</h2>
            <p>{{ issues.length }} 条，按问题大类展开；每条保留原件与依据</p>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <Button v-if="!historical && pendingIssues.length" variant="outline" size="sm" @click="openNextPending">
              复核下一条<span class="num text-xs text-muted-foreground">{{ pendingIssues.length }} 条待复核</span>
            </Button>
            <span v-else-if="historical" class="text-xs font-medium text-grade-suspect">历史快照只读</span>
            <span v-else class="text-xs text-grade-ok">线索已复核完</span>
            <Button v-if="check.run_id" variant="ghost" size="sm" @click="exportReport">导出报告</Button>
          </div>
        </header>

        <p v-if="!issues.length" class="px-5 py-8 text-[13px] text-muted-foreground">已查条款中没有发现排他性线索。</p>
        <div v-else class="category-list">
          <details v-for="(group, groupIndex) in groups" :key="group.key" class="category" :open="groupIndex === 0">
            <summary>
              <b>{{ group.name }}</b>
              <span>{{ group.about }}</span>
              <span class="num count">{{ group.items.length }} 条</span>
            </summary>
            <div class="issue-list">
              <article v-for="{ issue, n } in group.items" :id="`pre-c${n}`" :key="issue.id" class="issue-row">
                <div class="issue-main">
                  <span class="cid num">线索 {{ n }}</span>
                  <button type="button" class="clue-title" @click="openIssue(issue.id)">{{ issue.title }}</button>
                  <details v-if="issue.clue" class="clue-evidence">
                    <summary>{{ issue.quote || issue.clue.fact || issue.title }}</summary>
                    <div>
                      <figure v-for="item in issue.clue.evidence" :key="item.id">
                        <b>{{ item.file_name }}<template v-if="item.page_no"> · 第 {{ item.page_no }} 页</template></b>
                        <blockquote>{{ item.quote }}</blockquote>
                      </figure>
                      <p v-if="issue.clue.reason || issue.clue.inference"><b>判断理由：</b>{{ issue.clue.reason || issue.clue.inference }}</p>
                      <p v-if="issue.clue.other_explanations"><b>其他合理解释：</b>{{ issue.clue.other_explanations }}</p>
                      <p v-if="issue.clue.suggestion"><b>修改建议：</b>{{ issue.clue.suggestion }}</p>
                      <p v-if="issue.basis"><b>规则依据：</b>{{ issue.basis }}</p>
                    </div>
                  </details>
                  <p v-else class="pre-quote">{{ issue.quote }}</p>
                </div>
                <div class="issue-state">
                  <GradePill :grade="issue.grade" />
                  <span class="review-state">{{ REVIEW_LABEL[issue.clue?.review.verdict ?? 'pending'] ?? '待复核' }}</span>
                </div>
                <div class="issue-model">
                  <span v-if="issue.clue?.model_opinion" class="opinion-chip">
                    {{ VERDICT_LABEL[issue.clue.model_opinion] ?? issue.clue.model_opinion }}
                    {{ issue.clue.model_confidence != null ? issue.clue.model_confidence : '' }}
                  </span>
                  <span v-else class="rule-only">仅规则结论</span>
                  <details v-if="issue.clue?.model_reason || issue.clue?.fusion_decision" class="model-reason">
                    <summary>依据</summary>
                    <p v-if="issue.clue.model_reason">{{ issue.clue.model_reason }}</p>
                    <small v-if="issue.clue.fusion_decision">{{ issue.clue.fusion_decision }}</small>
                  </details>
                </div>
              </article>
            </div>
          </details>
        </div>
      </section>

      <details class="analysis-more">
        <summary>
          <span class="summary-title">分析覆盖与过程</span>
          <span class="summary-note">六段链路、七类问题覆盖、实际步骤和耗时</span>
          <span class="summary-action">展开 / 收起</span>
        </summary>
        <div class="analysis-more-body">
          <CapabilityLine v-if="links && links.length" :links="links" />
          <AnalysisBottom
            :coverage="coverageRows"
            :missing="[]"
            :steps="traceSteps ?? null"
            :steps-loading="traceLoading"
            :steps-error="traceError"
            :excluded-count="0"
            @retry="emit('retryTrace')"
          />
        </div>
      </details>
    </template>

    <IssueDrawer
      v-model:open="drawerOpen"
      :issue="focusIssue"
      :project-id="projectId"
      :can-review="canReview && !historical && Boolean(focusIssue?.clue)"
      :review-pending="reviewing"
      @review="(verdict: ReviewVerdict, note: string) => focusIssue && review({ issueId: focusIssue.id, verdict, note })"
    />
  </div>
</template>

<style scoped>
.clues-panel,
.analysis-more {
  margin-top: 16px;
}
.panel-h {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  min-height: 52px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--border);
}
.panel-h h2,
.summary-title {
  color: var(--foreground);
  font-size: 15px;
  font-weight: 600;
}
.panel-h p {
  margin-top: 2px;
  color: var(--muted-foreground);
  font-size: 12px;
}
.category + .category {
  border-top: 1px solid var(--border);
}
.category > summary {
  display: grid;
  grid-template-columns: minmax(140px, 0.3fr) minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  min-height: 46px;
  padding: 10px 18px;
  cursor: pointer;
  list-style: none;
  background: var(--muted);
}
.category > summary::-webkit-details-marker {
  display: none;
}
.category > summary b {
  font-size: 13px;
  font-weight: 600;
}
.category > summary span {
  color: var(--muted-foreground);
  font-size: 12px;
}
.category > summary .count {
  color: var(--foreground);
  white-space: nowrap;
}
.issue-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 120px 180px;
  gap: 16px;
  padding: 14px 18px;
  border-top: 1px solid var(--border);
}
.issue-main {
  min-width: 0;
}
.cid {
  display: block;
  margin-bottom: 3px;
  color: var(--muted-foreground);
  font-size: 12px;
}
.clue-title {
  display: block;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--foreground);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.55;
  text-align: left;
}
.clue-title:hover {
  color: var(--primary);
}
.clue-evidence summary {
  margin-top: 5px;
  color: var(--muted-foreground);
  font-size: 12px;
  line-height: 1.6;
  cursor: pointer;
}
.clue-evidence > div {
  margin-top: 8px;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  background: var(--muted);
}
.clue-evidence figure + figure {
  margin-top: 8px;
}
.clue-evidence figure b {
  display: block;
  color: var(--foreground);
  font-size: 12px;
  font-weight: 500;
}
.clue-evidence blockquote,
.clue-evidence p,
.pre-quote {
  margin-top: 5px;
  color: var(--muted-foreground);
  font-size: 12px;
  line-height: 1.7;
}
.issue-state,
.issue-model {
  min-width: 0;
}
.review-state {
  display: block;
  margin-top: 5px;
  color: var(--muted-foreground);
  font-size: 12px;
}
.opinion-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xs);
  background: var(--primary-soft);
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
}
.rule-only {
  color: var(--muted-foreground);
  font-size: 12px;
}
.model-reason summary {
  margin-top: 5px;
  color: var(--primary);
  font-size: 12px;
  cursor: pointer;
}
.model-reason p,
.model-reason small {
  display: block;
  margin-top: 6px;
  color: var(--muted-foreground);
  font-size: 12px;
  line-height: 1.7;
}
.analysis-more > summary {
  display: flex;
  min-height: 52px;
  cursor: pointer;
  list-style: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  padding: 12px 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-panel);
  background: var(--card);
  box-shadow: var(--shadow-card);
}
.analysis-more > summary::-webkit-details-marker {
  display: none;
}
.summary-note {
  min-width: 0;
  flex: 1;
  color: var(--muted-foreground);
  font-size: 12px;
}
.summary-action {
  color: var(--primary);
  font-size: 12px;
  white-space: nowrap;
}
.analysis-more-body {
  padding-top: 12px;
}
@media (max-width: 900px) {
  .issue-row {
    grid-template-columns: minmax(0, 1fr) 110px;
  }
  .issue-model {
    grid-column: 1 / -1;
  }
}
@media (max-width: 640px) {
  .category > summary {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .category > summary span:not(.count) {
    grid-column: 1 / -1;
  }
  .issue-row {
    grid-template-columns: 1fr;
  }
  .issue-model {
    grid-column: auto;
  }
}
</style>
