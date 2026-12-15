<script setup lang="ts">
/**
 * 标前：采购文件排他性。按定稿版式——
 * 结论卡 → 六段能力条 → 标前线索清单（按问题类型归纳，线索与原始证据、来源、规则结论、智能体意见）
 * → 分析覆盖与分析过程。点一条线索打开详情与复核抽屉。
 */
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
import type { Clue, CategoryCoverage, ReviewVerdict, TenderCheckResult, TenderIssue } from '@/lib/types/analysis'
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
}>()
const emit = defineEmits<{ ask: []; trace: []; run: []; retry: [] }>()

const issues = computed(() => props.check?.issues ?? [])
const cluesOfIssue = computed(() => issues.value.map((issue) => issue.clue).filter((clue): clue is Clue => Boolean(clue)))

const stats = computed(() => [
  { label: '招标文件', value: issues.value.length ? new Set(issues.value.map((issue) => issue.file_name).filter(Boolean)).size || 1 : 0 },
  { label: '线索', value: issues.value.length },
  { label: '问题类别', value: new Set(issues.value.map((issue) => issue.category)).size },
  { label: '待复核', value: cluesOfIssue.value.filter((clue) => clue.review.verdict === 'pending').length },
])

/* ---------------------------------- 按问题类型归纳 ---------------------------------- */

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

/* ---------------------------------- 详情与复核 ---------------------------------- */

const drawerOpen = ref(false)
const focusId = ref<string | null>(null)
const focusIssue = computed(() => issues.value.find((issue) => issue.id === focusId.value) ?? null)

function openIssue(issueId: string) {
  focusId.value = issueId
  drawerOpen.value = true
}

watch(
  [() => props.focusIssueId, issues],
  ([id]) => {
    if (id && issues.value.some((issue) => issue.id === id)) openIssue(id)
  },
  { immediate: true },
)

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

/** 分析覆盖与过程：把招标文件的七个类别与追踪里的步骤整理成通用结构 */
const coverageRows = computed<CategoryCoverage[]>(() => {
  const count = (key: string) => issues.value.filter((issue) => issue.category === key).length
  const order = ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7']
  return order.map((key) => ({ key: key as CategoryCoverage['key'], status: 'analysed' as const, hits: count(key), missing: null, how: null }))
})
</script>

<template>
  <div class="flex flex-col" data-pre-stage>
    <ErrorNotice v-if="error" :error="error" @retry="emit('retry')" />

    <div v-else-if="loading" class="flex flex-col gap-4" aria-hidden="true">
      <div class="panel p-5"><Skeleton class="h-40 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-44 w-full" /></div>
      <div class="panel p-5"><Skeleton class="h-72 w-full" /></div>
    </div>

    <!-- 还没有分析过招标文件 -->
    <section v-else-if="!check || check.status === 'never'" class="panel">
      <EmptyState
        :icon="FileSearch"
        title="还没有分析过招标文件"
        description="分析会提取招标文件里的资格条件、采购需求、技术参数与评审规则，按七项特征逐条比对，给出问题条款、原文位置、修改建议与法规依据。"
      >
        <Button :disabled="starting" @click="emit('run')">{{ starting ? '正在启动…' : '开始分析' }}</Button>
      </EmptyState>
    </section>

    <!-- 分析进行中 -->
    <section v-else-if="check.status === 'running'" class="panel p-5">
      <div class="flex flex-col gap-3" role="status" aria-live="polite">
        <h2 class="text-[15px] font-semibold">分析进行中</h2>
        <p class="text-[13px] text-muted-foreground">正在提取招标文件的条款并逐条比对；完成后自动显示结论。</p>
        <Skeleton class="h-24 w-full" />
        <Skeleton class="h-32 w-full" />
      </div>
    </section>

    <template v-else>
      <!-- 一、结论 -->
      <CaseConclusion
        :grade="check.grade ?? null"
        caption="标前项目风险等级"
        :headline="check.conclusion ?? ''"
        :basis="check.rating_reason ?? ''"
        :stats="stats"
        :synthesis="check.synthesis"
      />

      <!-- 二、本次分析链路 -->
      <CapabilityLine v-if="links && links.length" :links="links" />

      <!-- 三、标前线索清单 -->
      <section class="panel clues-panel">
        <header class="panel-h">
          <h2>标前线索清单</h2>
          <span class="note">{{ issues.length }} 条，按问题类型归纳 · 每条线索保留原件与依据</span>
          <span class="more">
            <button v-if="check.run_id" type="button" class="more-btn" @click="exportReport">导出报告</button>
          </span>
        </header>
        <p v-if="!issues.length" class="px-5 py-8 text-[13px] text-muted-foreground">已查条款中没有发现排他性线索。</p>
        <div v-else class="pre-table-wrap">
          <table class="pre-table">
            <colgroup>
              <col style="width: 48%" />
              <col style="width: 12%" />
              <col style="width: 14%" />
              <col style="width: 26%" />
            </colgroup>
            <thead>
              <tr>
                <th>线索与原始证据</th>
                <th>来源</th>
                <th>规则结论</th>
                <th>智能体意见</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="group in groups" :key="group.key">
                <tr class="cat">
                  <td colspan="4">
                    <b>{{ group.name }}</b>
                    <span>{{ group.about }}</span>
                    <span class="num count">{{ group.items.length }} 条</span>
                  </td>
                </tr>
                <tr v-for="{ issue, n } in group.items" :id="`pre-c${n}`" :key="issue.id">
                  <td>
                    <span class="cid num">线索 {{ n }} · {{ group.name }}</span>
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
                  </td>
                  <td class="mut">{{ issue.file_name ? '招标文件' : '招标文件' }}</td>
                  <td>
                    <GradePill :grade="issue.grade" />
                    <span class="review-state">{{ REVIEW_LABEL[issue.clue?.review.verdict ?? 'pending'] ?? '待复核' }}</span>
                  </td>
                  <td>
                    <template v-if="issue.clue?.model_opinion">
                      <span class="opinion-chip">
                        <i aria-hidden="true" />
                        {{ VERDICT_LABEL[issue.clue.model_opinion] ?? issue.clue.model_opinion }}
                        {{ issue.clue.model_confidence != null ? issue.clue.model_confidence : '' }}
                      </span>
                      <details v-if="issue.clue.model_reason || issue.clue.fusion_decision" class="model-reason">
                        <summary>依据</summary>
                        <p v-if="issue.clue.model_reason">{{ issue.clue.model_reason }}</p>
                        <small v-if="issue.clue.fusion_decision">{{ issue.clue.fusion_decision }}</small>
                      </details>
                    </template>
                    <span v-else class="rule-only">仅规则结论</span>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 四、分析覆盖与分析过程 -->
      <AnalysisBottom :coverage="coverageRows" :missing="[]" :steps="traceSteps ?? null" :excluded-count="0" />
    </template>

    <IssueDrawer
      v-model:open="drawerOpen"
      :issue="focusIssue"
      :project-id="projectId"
      :can-review="canReview && Boolean(focusIssue?.clue)"
      :review-pending="reviewing"
      @review="(verdict: ReviewVerdict, note: string) => focusIssue && review({ issueId: focusIssue.id, verdict, note })"
    />
  </div>
</template>

<style scoped>
.clues-panel {
  margin-top: 22px;
}
.panel-h {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 55px;
  padding: 14px 20px;
  border-bottom: 1px solid #e6e9ee;
}
.panel-h h2 {
  color: #1a263b;
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
}
.panel-h .note {
  color: #657287;
  font-size: 13px;
}
.panel-h .more {
  margin-left: auto;
}
.more-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--primary);
  font-size: 13px;
  cursor: pointer;
}
.pre-table-wrap {
  overflow-x: auto;
}
.pre-table {
  width: 100%;
  min-width: 860px;
  border-collapse: collapse;
  table-layout: fixed;
}
.pre-table th {
  padding: 10px 14px;
  border-bottom: 1px solid var(--border);
  background: #f7f8fa;
  color: #667386;
  font-size: 12px;
  font-weight: 500;
  text-align: left;
}
.pre-table td {
  padding: 13px 14px;
  border-bottom: 1px solid #e6e9ee;
  font-size: 13px;
  vertical-align: middle;
}
.pre-table .cat td {
  padding: 10px 14px;
  border-top: 1px solid #d7dde6;
  background: #f0f3f7;
}
.pre-table .cat b {
  margin-right: 8px;
  font-size: 13px;
}
.pre-table .cat span {
  color: #667386;
  font-size: 12px;
}
.pre-table .cat .count {
  float: right;
  color: #465365;
}
.cid {
  display: block;
  margin-bottom: 3px;
  color: #667386;
  font-size: 12px;
}
.clue-title {
  display: block;
  padding: 0;
  border: 0;
  background: transparent;
  color: #17202e;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.55;
  text-align: left;
  cursor: pointer;
}
.clue-title:hover {
  color: var(--primary);
}
.clue-evidence summary {
  margin-top: 4px;
  color: #667386;
  font-size: 12px;
  line-height: 1.6;
  cursor: pointer;
}
.clue-evidence > div {
  margin-top: 8px;
  padding: 10px 12px;
  border-radius: 6px;
  background: #f8fafc;
}
.clue-evidence figure + figure {
  margin-top: 8px;
}
.clue-evidence figure b {
  display: block;
  color: #465365;
  font-size: 12px;
  font-weight: 500;
}
.clue-evidence blockquote {
  margin: 4px 0 0;
  color: #66788f;
  font-size: 12px;
  line-height: 1.7;
}
.clue-evidence p {
  margin-top: 6px;
  color: #465365;
  font-size: 12px;
  line-height: 1.65;
}
.pre-quote {
  margin-top: 4px;
  color: #667386;
  font-size: 12px;
}
.mut {
  color: #667386;
}
.review-state {
  display: block;
  margin-top: 5px;
  color: #718097;
  font-size: 12px;
}
.opinion-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border: 1px solid var(--gold-border);
  border-radius: 4px;
  background: var(--gold-soft);
  color: var(--gold-strong);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.opinion-chip i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--gold);
}
.rule-only {
  color: #738297;
  font-size: 12px;
}
.model-reason summary {
  margin-top: 5px;
  color: #667386;
  font-size: 12px;
  cursor: pointer;
}
.model-reason p {
  margin-top: 6px;
  color: #52647d;
  font-size: 12px;
  line-height: 1.7;
}
.model-reason small {
  display: block;
  margin-top: 5px;
  color: #74839a;
  font-size: 12px;
}
</style>
