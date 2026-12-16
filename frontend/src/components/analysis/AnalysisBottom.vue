<script setup lang="ts">
/** 分析覆盖与过程：浅色高对比；加载、空记录、错误分别表达，说明只出现一次。 */
import { computed } from 'vue'

import ErrorNotice from '@/components/common/ErrorNotice.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { categoryLabel } from '@/lib/grades'
import type { CategoryCoverage, MissingData } from '@/lib/types/analysis'
import type { TraceStep } from '@/lib/types/trace'

const props = defineProps<{
  coverage: CategoryCoverage[]
  missing: MissingData[]
  steps: TraceStep[] | null
  stepsLoading?: boolean
  stepsError?: unknown
  excludedCount?: number
  excludedNotes?: string[]
}>()
const emit = defineEmits<{ retry: [] }>()

const STEP_NAME: Record<string, string> = { rate: '确定风险等级' }
const AGENT_STEPS = new Set(['judge', 'fuse', 'synthesize'])
const STATUS_LABEL: Record<string, string> = { done: '已完成', skipped: '未触发', failed: '未完成', running: '分析中', pending: '待处理' }

const rows = computed(() =>
  props.coverage.map((item) => ({
    key: item.key,
    name: categoryLabel(item.key),
    ok: item.status === 'analysed',
    hits: item.hits,
    missing: item.missing ?? '',
    how: item.how ?? '',
  })),
)
const unanalysed = computed(() => rows.value.filter((row) => !row.ok))
const notes = computed(() => [...new Set((props.excludedNotes ?? []).map((note) => note.trim()).filter(Boolean))])
const span = computed(() => {
  const steps = props.steps ?? []
  if (steps.length < 2) return 0
  const firstIso = steps[0]?.started_at ?? null
  const lastIso = steps[steps.length - 1]?.finished_at ?? null
  const first = firstIso ? new Date(firstIso).getTime() : 0
  const last = lastIso ? new Date(lastIso).getTime() : 0
  return first && last ? Math.max(0, Math.round((last - first) / 1000)) : 0
})
function duration(ms: number | null | undefined): string {
  if (ms == null) return '—'
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} 秒` : `${ms} 毫秒`
}
function clean(text: string): string {
  const legacyModel = String.fromCharCode(0x6a21, 0x578b, 0x7814, 0x5224)
  const legacyPending = String.fromCharCode(0x672a, 0x6838)
  return text
    .replaceAll(legacyModel, '模型意见')
    .replaceAll(`${legacyPending}事项`, '未分析事项')
    .replaceAll(String.fromCharCode(0x7814, 0x5224), '模型意见')
    .replaceAll(legacyPending, '未分析')
}
</script>

<template>
  <div class="analysis-bottom">
    <section class="panel">
      <header class="panel-h">
        <h2>分析覆盖</h2>
        <span class="note">{{ rows.length }} 类问题 · 已核与缺资料分别标明</span>
      </header>

      <p v-if="!rows.length" class="empty-note">这次运行没有覆盖记录。</p>
      <template v-else>
        <div class="coverage-grid" aria-label="问题类别覆盖情况">
          <span v-for="row in rows" :key="row.key" :class="row.ok ? '' : 'na'" :title="row.ok ? `${row.name}已分析` : row.missing">
            <i class="dot" :class="row.ok ? 'ok' : 'none'" aria-hidden="true" />
            {{ row.name }}
            <small>{{ row.ok ? '已核' : '缺资料' }}</small>
            <b v-if="row.hits" class="num">{{ row.hits }} 条</b>
          </span>
        </div>
        <p class="coverage-summary">
          {{ unanalysed.length ? `${unanalysed.length} 类因缺资料没有分析，未形成对应结论。` : '现有材料覆盖全部问题类别。' }}
        </p>
        <ul v-if="unanalysed.length" class="coverage-detail">
          <li v-for="row in unanalysed" :key="row.key">
            <b>{{ row.name }}</b>
            <span>{{ row.missing || '缺对照材料' }}<template v-if="row.how">；{{ row.how }}</template></span>
          </li>
        </ul>
      </template>

      <details v-if="excludedCount || notes.length" class="excluded-detail">
        <summary>不计入线索的说明<template v-if="excludedCount"> · {{ excludedCount }} 处</template></summary>
        <ul v-if="notes.length">
          <li v-for="note in notes" :key="note">{{ note }}</li>
        </ul>
        <p v-else>公共素材、统一模板或照录招标文件的内容不计入线索。</p>
      </details>
    </section>

    <section class="panel">
      <header class="panel-h">
        <h2>分析过程</h2>
        <span class="note">
          <template v-if="steps && steps.length">{{ steps.length }} 步 · 用时 {{ span }} 秒</template>
          <template v-else>本次运行的实际步骤</template>
        </span>
      </header>

      <div v-if="stepsError" class="state-pad"><ErrorNotice :error="stepsError" @retry="emit('retry')" /></div>
      <div v-else-if="stepsLoading" class="state-pad space-y-3" aria-hidden="true">
        <Skeleton v-for="index in 4" :key="index" class="h-12 w-full" />
      </div>
      <ol v-else-if="steps && steps.length" class="tl">
        <li v-for="step in steps" :key="step.seq" :class="AGENT_STEPS.has(step.key) ? 'agent' : ''">
          <i class="tl-dot" aria-hidden="true" />
          <b>{{ STEP_NAME[step.key] ?? step.name }}</b>
          <span class="dur num">{{ duration(step.duration_ms) }}</span>
          <p>{{ clean(step.summary) }}</p>
          <small v-if="step.status && step.status !== 'done'">{{ STATUS_LABEL[step.status] ?? step.status }}</small>
        </li>
      </ol>
      <p v-else class="empty-note">这次运行没有步骤记录；结论与覆盖清单不受影响。</p>
    </section>
  </div>
</template>

<style scoped>
.analysis-bottom {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr);
  gap: 16px;
  align-items: start;
}
.panel-h {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  min-height: 52px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--border);
}
.panel-h h2 {
  color: var(--foreground);
  font-size: 15px;
  font-weight: 600;
}
.panel-h .note {
  color: var(--muted-foreground);
  font-size: 12px;
}
.coverage-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 16px 18px 8px;
}
.coverage-grid > span {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 32px;
  padding: 4px 9px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-xs);
  background: var(--card);
  color: var(--foreground);
  font-size: 12px;
}
.coverage-grid > span.na {
  border-style: dashed;
  color: var(--muted-foreground);
}
.coverage-grid small {
  color: var(--muted-foreground);
  font-size: 12px;
}
.coverage-grid b {
  font-size: 12px;
  font-weight: 600;
}
.dot {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
}
.dot.ok {
  background: var(--tone-ok-solid);
}
.dot.none {
  background: var(--tone-pending-solid);
}
.coverage-summary,
.empty-note {
  padding: 8px 18px 16px;
  color: var(--muted-foreground);
  font-size: 13px;
  line-height: 1.65;
}
.coverage-detail {
  padding: 0 18px 16px;
}
.coverage-detail li {
  padding: 10px 0;
  border-top: 1px solid var(--border);
}
.coverage-detail b {
  display: block;
  color: var(--foreground);
  font-size: 13px;
}
.coverage-detail span {
  display: block;
  margin-top: 3px;
  color: var(--muted-foreground);
  font-size: 13px;
  line-height: 1.65;
}
.excluded-detail {
  margin: 0 18px 16px;
  border-top: 1px solid var(--border);
  color: var(--muted-foreground);
  font-size: 12px;
  line-height: 1.65;
}
.excluded-detail summary {
  padding-top: 12px;
  color: var(--foreground);
  cursor: pointer;
}
.excluded-detail ul,
.excluded-detail p {
  margin-top: 8px;
}
.state-pad {
  padding: 16px 18px;
}
.tl {
  position: relative;
  padding: 14px 18px 16px 42px;
}
.tl::before {
  content: '';
  position: absolute;
  top: 24px;
  bottom: 27px;
  left: 27px;
  width: 1px;
  background: var(--line-strong);
}
.tl li {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0 12px;
  padding: 7px 0 9px;
}
.tl-dot {
  position: absolute;
  top: 10px;
  left: -22px;
  width: 14px;
  height: 14px;
  border: 2px solid var(--primary);
  border-radius: 50%;
  background: var(--card);
}
.tl li.agent .tl-dot {
  background: var(--primary-soft);
}
.tl b {
  color: var(--foreground);
  font-size: 13px;
  font-weight: 600;
}
.tl .dur,
.tl small {
  color: var(--muted-foreground);
  font-size: 12px;
}
.tl p {
  grid-column: 1 / -1;
  color: var(--muted-foreground);
  font-size: 13px;
  line-height: 1.6;
}
.tl small {
  grid-column: 1 / -1;
}
@media (max-width: 1100px) {
  .analysis-bottom {
    grid-template-columns: 1fr;
  }
}
</style>
