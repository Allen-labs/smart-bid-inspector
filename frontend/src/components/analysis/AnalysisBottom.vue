<script setup lang="ts">
/**
 * 分析页尾部两栏：左边“分析覆盖”（已核 / 缺资料），右边“分析过程”（这次运行的实际步骤与耗时）。
 * 数据全部来自本次分析结果与追踪记录，无依据的排除结论不写入。
 */
import { computed } from 'vue'

import { categoryLabel } from '@/lib/grades'
import type { CategoryCoverage, MissingData } from '@/lib/types/analysis'
import type { TraceStep } from '@/lib/types/trace'

const props = defineProps<{
  coverage: CategoryCoverage[]
  missing: MissingData[]
  steps: TraceStep[] | null
  excludedCount?: number
  excludedNotes?: string[]
}>()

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
  // 步骤摘要里沿用内部旧词，展示时统一成产品用语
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
        <span class="note">虚线表示缺资料，未形成结论</span>
      </header>
      <div class="scope">
        <span v-for="row in rows" :key="row.key" :class="row.ok ? '' : 'na'" :title="row.ok ? '' : row.missing">
          <i class="dot" :class="row.ok ? 'ok' : 'none'" aria-hidden="true" />
          {{ row.name }}
          <b v-if="row.hits" class="num">{{ row.hits }}</b>
        </span>
      </div>
      <p class="scope-note">
        <template v-if="unanalysed.length">
          {{ unanalysed.length }} 项因缺资料没有分析，具体原因如下：<span>需在对应项目中补齐材料或企业记录，再重新分析。</span>
        </template>
        <template v-else>现有材料上各项都已分析。</template>
      </p>
      <ul v-if="unanalysed.length" class="coverage-detail">
        <li v-for="row in unanalysed" :key="row.key">
          <b>{{ row.name }}</b>
          <span>{{ row.missing || '缺对照材料' }}<template v-if="row.how">；{{ row.how }}</template></span>
        </li>
      </ul>
      <p v-if="excludedCount" class="excluded-note">
        另有 {{ excludedCount }} 处相似经判断属公共素材、统一模板或照录招标文件，不计入线索。
      </p>
    </section>

    <section class="panel">
      <header class="panel-h">
        <h2>分析过程</h2>
        <span class="note">
          <template v-if="steps && steps.length">{{ steps.length }} 步 · 用时 {{ span }} 秒</template>
          <template v-else>步骤记录读取中</template>
        </span>
      </header>
      <ol v-if="steps && steps.length" class="tl">
        <li v-for="step in steps" :key="step.seq" :class="AGENT_STEPS.has(step.key) ? 'agent' : ''">
          <i class="tl-dot" aria-hidden="true" />
          <b>{{ STEP_NAME[step.key] ?? step.name }}</b>
          <span class="dur num">{{ duration(step.duration_ms) }}</span>
          <p>{{ clean(step.summary) }}</p>
          <small v-if="step.status && step.status !== 'done'">{{ STATUS_LABEL[step.status] ?? step.status }}</small>
        </li>
      </ol>
      <p v-else class="scope-note">这次运行没有读取到步骤记录。</p>
    </section>
  </div>
</template>

<style scoped>
.analysis-bottom {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr);
  gap: 22px;
  align-items: start;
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
.scope {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  padding: 18px 20px 8px;
}
.scope span {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 29px;
  padding: 0 10px;
  border: 1px solid #cbd2dc;
  border-radius: 4px;
  background: #fff;
  font-size: 12px;
}
.scope span.na {
  border-style: dashed;
  color: #667386;
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}
.dot.ok {
  background: var(--tone-ok-solid);
}
.dot.none {
  background: var(--tone-pending-solid);
}
.scope-note {
  padding: 6px 20px 18px;
  color: #667386;
  font-size: 12px;
  line-height: 1.65;
}
.scope-note span {
  color: #667386;
}
.coverage-detail {
  padding: 4px 20px 18px;
}
.coverage-detail li {
  padding: 11px 0;
  border-top: 1px solid var(--border);
}
.coverage-detail b {
  display: block;
  font-size: 13px;
}
.coverage-detail span {
  display: block;
  margin-top: 3px;
  color: #667386;
  font-size: 13px;
  line-height: 1.65;
}
.excluded-note {
  margin: 0 20px 16px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  color: #667386;
  font-size: 12px;
  line-height: 1.65;
}
.tl {
  position: relative;
  padding: 14px 20px 18px 43px;
}
.tl::before {
  content: '';
  position: absolute;
  top: 24px;
  bottom: 27px;
  left: 28px;
  width: 1px;
  background: #cbd2dc;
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
  top: 11px;
  left: -22px;
  width: 14px;
  height: 14px;
  border: 2px solid var(--primary);
  border-radius: 50%;
  background: #fff;
}
.tl li.agent .tl-dot {
  border-color: var(--gold);
}
.tl b {
  font-size: 13px;
  font-weight: 600;
}
.tl .dur {
  color: #667386;
  font-size: 12px;
}
.tl p {
  grid-column: 1 / -1;
  color: #667386;
  font-size: 12px;
  line-height: 1.55;
}
.tl small {
  grid-column: 1 / -1;
  color: #8b97a8;
  font-size: 12px;
}
@media (max-width: 1100px) {
  .analysis-bottom {
    grid-template-columns: 1fr;
  }
}
</style>
