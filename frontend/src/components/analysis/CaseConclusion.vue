<script setup lang="ts">
/**
 * 项目结论卡：分析页第一屏，按定稿样式排——等级 + 一句话结论 + 定级依据 + 智能体来源说明 + 四个关键数字。
 * 不用圆盘和大色块，读起来像一份工作文书的首页。
 */
import { CircleAlert } from '@lucide/vue'
import { computed } from 'vue'

import type { AnalysisScope, ProjectJudgement, RiskGrade, TenderGrade } from '@/lib/types/analysis'
import { gradeTone } from '@/lib/grades'

const props = defineProps<{
  grade: RiskGrade | TenderGrade | null
  caption?: string
  headline: string
  basis: string
  stats: Array<{ label: string; value: number | string }>
  synthesis?: ProjectJudgement | null
  scope?: AnalysisScope | null
}>()

const tone = computed(() => gradeTone(props.grade))
const TONE_CLASS: Record<string, string> = {
  high: 'text-grade-high',
  suspect: 'text-grade-suspect',
  watch: 'text-grade-watch',
  ok: 'text-grade-ok',
  pending: 'text-grade-pending',
}
const judged = computed(() => Boolean(props.synthesis?.available))
const seconds = computed(() => {
  const ms = props.synthesis?.latency_ms ?? 0
  return ms ? `${(ms / 1000).toFixed(1)} 秒` : ''
})
</script>

<template>
  <section class="case-conclusion" data-conclusion-card>
    <div class="case-summary-label">
      {{ caption ?? '项目风险等级' }}
      <b :class="TONE_CLASS[tone] ?? 'text-grade-pending'">{{ grade ?? '暂无法评级' }}</b>
      <span v-if="scope && scope.level === 'preliminary'" class="case-scope">
        <CircleAlert :size="13" :stroke-width="1.75" aria-hidden="true" />
        初步分析 · 已核 {{ scope.analysed }}/{{ scope.total }} 项<template v-if="scope.missing_names.length">，{{ scope.missing_names.join('、') }}因缺资料未分析</template>
      </span>
    </div>
    <div class="case-summary">
      <h2>{{ headline }}</h2>
      <p v-if="basis">定级依据：{{ basis }}</p>
    </div>
    <div class="case-source">
      <template v-if="synthesis">
        <template v-if="judged">
          智能体归纳意见 · <span class="num">{{ synthesis.points.length }}</span> 条推理依据 · 结论交人工复核
          <template v-if="seconds"> · 用时 <span class="num">{{ seconds }}</span></template>
        </template>
        <template v-else>本次未生成项目级智能归纳，结论按规则比对结果给出</template>
      </template>
      <template v-else>结论按规则比对结果给出，交人工复核</template>
    </div>
    <dl class="case-stats">
      <div v-for="stat in stats" :key="stat.label">
        <dt>{{ stat.label }}</dt>
        <dd class="num">{{ stat.value }}</dd>
      </div>
    </dl>
  </section>
</template>

<style scoped>
.case-conclusion {
  background: #fff;
  border: 1px solid #dce3ed;
  border-radius: 10px;
  box-shadow: var(--shadow-card);
}
.case-summary-label {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 13px;
  margin: 0 24px;
  padding-top: 17px;
  color: #69778e;
  font-size: 13px;
}
.case-summary-label > b {
  font-size: 14px;
  font-weight: 600;
}
.case-scope {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border: 1px solid var(--tone-watch-border);
  border-radius: 4px;
  background: var(--tone-watch-bg);
  color: var(--tone-watch);
  font-size: 12px;
}
.case-summary {
  padding: 6px 24px 20px;
}
.case-summary h2 {
  color: #1d2a40;
  font-size: 21px;
  font-weight: 600;
  line-height: 1.65;
}
.case-summary p {
  margin-top: 9px;
  color: #53627b;
  font-size: 14px;
  line-height: 1.8;
}
.case-source {
  padding: 13px 24px;
  border-top: 1px solid var(--border);
  background: var(--primary-soft);
  color: var(--primary);
  font-size: 13px;
}
.case-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0;
  padding: 13px 24px 16px;
  border-top: 1px solid #e5e9ef;
}
.case-stats > div {
  display: flex;
  align-items: baseline;
  gap: 9px;
  padding-left: 24px;
  border-left: 1px solid #e1e6ed;
}
.case-stats > div:first-child {
  padding-left: 0;
  border-left: 0;
}
.case-stats dt {
  color: #65738b;
  font-size: 13px;
}
.case-stats dd {
  margin: 0;
  color: #233047;
  font-size: 23px;
  font-weight: 500;
}
@media (max-width: 720px) {
  .case-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    row-gap: 12px;
  }
  .case-stats > div:nth-child(3) {
    padding-left: 0;
    border-left: 0;
  }
}
</style>
