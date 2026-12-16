<script setup lang="ts">
/**
 * 风险分析报告的“纸”：居中一张可以签发的文书。
 * 按定稿结构：封面（品牌、项目名、阶段与材料信息）→ 评级结论 → 四个关键数字 →
 * 一、分析摘要（研判要点 + 结论构成 + 两组条形图）→ 二、线索清单（按问题大类分组，含事实依据与成对证据）
 * → 三、关联图谱 → 四、未分析事项 → 五、复核记录与附录。
 * 打印时只留这张纸，按 A4 出。
 */
import { computed, nextTick, ref } from 'vue'

import BrandMark from '@/components/brand/BrandMark.vue'
import GradePill from '@/components/common/GradePill.vue'
import { categoryLabel, gradeTone } from '@/lib/grades'
import { formatTime } from '@/lib/format'
import type { AnalysisReport, JudgementPoint, ProjectJudgement, ReportClue, RiskGrade } from '@/lib/types/analysis'

const props = defineProps<{ report: AnalysisReport }>()

const TONE_CLASS: Record<string, string> = {
  high: 'tone-high',
  suspect: 'tone-suspect',
  watch: 'tone-watch',
  ok: 'tone-ok',
  pending: 'tone-pending',
}
const tone = computed(() => TONE_CLASS[gradeTone(props.report.grade)] ?? 'tone-pending')
/* ---------------------------------- 封面与指标 ---------------------------------- */

const cover = computed(() => props.report.cover)
const metaItems = computed(() => [
  { label: '分析阶段', value: cover.value?.stage ?? '投标文件分析' },
  { label: '采购方式', value: cover.value?.procurement_mode ?? props.report.project.procurement_mode },
  {
    label: cover.value?.compiler && cover.value.compiler !== '系统自动生成' ? '经办人' : '生成方式',
    value: cover.value?.compiler ?? props.report.record.operator ?? '—',
  },
  { label: '复核人', value: cover.value?.reviewer ?? props.report.record.reviewer ?? '尚未复核' },
  { label: '报告日期', value: cover.value?.date ?? formatTime(props.report.generated_at, false) },
  { label: '材料范围', value: cover.value?.materials ?? `${props.report.summary.document_count} 份材料` },
])

const clues = computed(() => props.report.clues ?? [])
const compact = ref(false)
const expandedCategories = ref(new Set<string>())
const expandedRelations = ref(new Set<string>())

const clueById = computed(() => new Map(clues.value.map((clue) => [clue.id, clue])))
const clueByRuleTitle = computed(() => {
  const map = new Map<string, ReportClue | null>()
  for (const clue of clues.value) {
    const key = `${clue.rule_id}|${clue.title.replace(/\s+/g, ' ').trim()}`
    map.set(key, map.has(key) ? null : clue)
  }
  return map
})
function clueForIndex(row: ProjectJudgement['clueIndex'][number]): ReportClue | null {
  if (row.finding_id !== undefined) return clueById.value.get(row.finding_id) ?? null
  const title = row.title.replace(/\s+/g, ' ').trim()
  const exact = clueByRuleTitle.value.get(`${row.rule_id}|${title}`)
  if (exact) return exact
  // 历史 describe 会截断标题；同规则下允许多个候选时绝不猜。
  const candidates = clues.value.filter(
    (clue) => clue.rule_id === row.rule_id && Boolean(title) && clue.title.replace(/\s+/g, ' ').trim().startsWith(title),
  )
  return candidates.length === 1 ? candidates[0]! : null
}
const displayById = computed(() => {
  const map = new Map<string, number>()
  const used = new Set<number>()
  for (const row of props.report.judgement?.clueIndex ?? []) {
    if (used.has(row.n)) continue
    const clue = clueForIndex(row)
    if (!clue || map.has(clue.id)) continue
    map.set(clue.id, row.n)
    used.add(row.n)
  }
  let next = 1
  for (const clue of clues.value) {
    if (map.has(clue.id)) continue
    while (used.has(next)) next += 1
    map.set(clue.id, next)
    used.add(next)
  }
  return map
})
const findingAnchor = (id: string) => `report-finding-${id}`
function referenceTargets(point: JudgementPoint): Array<{ id: string; n: number }> {
  const targets: Array<{ id: string; n: number }> = []
  const seen = new Set<string>()
  const add = (clue: ReportClue | null) => {
    if (!clue || seen.has(clue.id)) return
    seen.add(clue.id)
    targets.push({ id: clue.id, n: displayById.value.get(clue.id) ?? 0 })
  }
  if (point.finding_ids !== undefined) {
    for (const id of point.finding_ids) add(clueById.value.get(id) ?? null)
  } else {
    for (const n of point.clues) {
      const row = props.report.judgement?.clueIndex.find((item) => item.n === n)
      if (row) add(clueForIndex(row))
    }
  }
  return targets
}
async function openFinding(id: string) {
  const clue = clueById.value.get(id)
  if (!clue) return
  expandedCategories.value = new Set(expandedCategories.value).add(clue.category_name)
  await nextTick()
  const anchor = findingAnchor(id)
  window.history.replaceState(null, '', `#${anchor}`)
  document.getElementById(anchor)?.scrollIntoView?.({ block: 'start' })
}

const pendingCount = computed(() => {
  if (clues.value.length) return clues.value.filter((clue) => clue.review_status === 'pending').length
  return props.report.issues.flatMap((issue) => issue.clues).filter((clue) => props.report.issues.some((i) => i.review_status === 'pending' && i.clues.some((c) => c.id === clue.id))).length
})
const kpis = computed(() => [
  { label: '投标人', value: props.report.summary.bidder_count },
  { label: '材料', value: props.report.summary.document_count },
  { label: '线索', value: props.report.summary.clue_count },
  { label: '待复核', value: pendingCount.value },
])

/* ---------------------------------- 一、分析摘要 ---------------------------------- */

/** 去掉研判要点里的 [1][2] 标记，改用“依据：线索 1、2、3”单列 */
function noRefs(text: string): string {
  return text.replace(/\s*\[\d+\]/g, '').replace(/\s+([，。；])/g, '$1').trim()
}
const points = computed(() => (props.report.judgement?.points ?? []).filter((point) => point.text?.trim()))
const summaryParagraphs = computed(() => (points.value.length ? [] : (props.report.summary.paragraphs ?? []).slice(0, 3)))

const GRADE_META: Array<{ grade: RiskGrade; label: string; tone: string }> = [
  { grade: '重点核查', label: '重点', tone: 'high' },
  { grade: '疑似异常', label: '疑似', tone: 'suspect' },
  { grade: '一般关注', label: '一般关注', tone: 'watch' },
  { grade: '未发现异常', label: '未发现异常', tone: 'ok' },
  { grade: '暂无法评级', label: '暂无法评级', tone: 'none' },
]
const gradeSegs = computed(() => {
  const counts = props.report.grade_counts ?? {}
  const source = Object.keys(counts).length
    ? counts
    : clues.value.reduce<Partial<Record<RiskGrade, number>>>((acc, clue) => {
        acc[clue.grade] = (acc[clue.grade] ?? 0) + 1
        return acc
      }, {})
  const total = clues.value.length || props.report.summary.clue_count || 1
  return GRADE_META.map((meta) => ({ ...meta, n: source[meta.grade] ?? 0, pct: Math.round(((source[meta.grade] ?? 0) / Math.max(1, total)) * 100) })).filter((row) => row.n > 0)
})
const gradeTotal = computed(() => gradeSegs.value.reduce((sum, row) => sum + row.n, 0))

const categoryRows = computed(() => {
  if (props.report.category_rows?.length) return props.report.category_rows
  const map = new Map<string, number>()
  for (const clue of clues.value) map.set(clue.category_name, (map.get(clue.category_name) ?? 0) + 1)
  if (!map.size) {
    for (const issue of props.report.issues)
      for (const clue of issue.clues) map.set(categoryLabel(clue.category), (map.get(categoryLabel(clue.category)) ?? 0) + 1)
  }
  return [...map.entries()].map(([name, count]) => ({ name, count, top_grade: '', share: '', rules: '' }))
})
const maxCategory = computed(() => Math.max(1, ...categoryRows.value.map((row) => row.count)))

const bidderRows = computed(() => {
  if (props.report.bidder_counts?.length) return props.report.bidder_counts
  return props.report.graph.nodes
    .filter((node) => node.kind === 'bidder')
    .map((node) => ({ name: node.label, count: Number(node.sub?.match(/\d+/)?.[0] ?? 0) }))
    .filter((row) => row.count > 0)
})
const maxBidder = computed(() => Math.max(1, ...bidderRows.value.map((row) => row.count)))
function shortName(name: string): string {
  return name.replace(/[（(].*?[)）]/g, '').replace(/^.*?(?:上海|北京|中国)/, '').replace(/(?:股份)?有限公司$/, '').slice(0, 4) || name
}

/* ---------------------------------- 二、线索清单 ---------------------------------- */

const shortTitle = (title: string) => (title.length > 46 ? `${title.slice(0, 46)}…` : title)
const groups = computed(() => {
  const map = new Map<string, { name: string; items: Array<{ clue: ReportClue; n: number }> }>()
  clues.value.forEach((clue) => {
    const entry = map.get(clue.category_name) ?? { name: clue.category_name, items: [] }
    entry.items.push({ clue, n: displayById.value.get(clue.id) ?? 0 })
    map.set(clue.category_name, entry)
  })
  return [...map.values()]
})
const REVIEW_LABEL: Record<string, string> = { pending: '待复核', confirmed: '已确认', excluded: '已排除', to_verify: '待核' }

/* ---------------------------------- 三、关联图谱 ---------------------------------- */

const relationColumns = computed(() => props.report.relation_columns ?? [])
const relationRows = computed(() => props.report.relation_rows ?? [])
const relationSections = computed(() => {
  const sections = new Map<string, Array<Record<string, string>>>()
  for (const row of relationRows.value) {
    const type = row['关系类型'] || '文件/行为证据'
    const items = sections.get(type) ?? []
    items.push(row)
    sections.set(type, items)
  }
  return [...sections.entries()].map(([type, rows]) => ({ type, rows }))
})
const groupRows = computed(() =>
  props.report.issues.map((issue) => {
    const matched = (props.report.judgement?.groups ?? []).find(
      (group) => group.parties.length === issue.bidders.length && group.parties.every((party) => issue.bidders.includes(party)),
    )
    return {
      id: issue.group_id,
      parties: issue.bidders.map(shortName).join(' × '),
      full: issue.bidders.join(' × '),
      grade: issue.grade,
      clues: issue.clues.length,
      items: issue.clues.map((clue) => ({ id: clue.id, title: clue.title, short: shortTitle(clue.title) })),
      chain: (matched?.chain ?? issue.conclusion).replace(/\[\d+\]/g, '').replace(/\s+([，。；])/g, '$1').trim(),
      next: matched?.next ?? '',
    }
  }),
)

/* ---------------------------------- 四、未分析事项 ---------------------------------- */

const unanalysed = computed(() =>
  props.report.unanalysed.map((item) => ({ name: categoryLabel(item.category), reason: item.reason.replace(/^缺/, '缺').trim() })),
)

/* ---------------------------------- 五、复核记录与附录 ---------------------------------- */

const reviewRecords = computed(() => props.report.review_records ?? [])
const reviewColumns = computed(() => {
  const keys = new Set<string>()
  for (const record of reviewRecords.value) for (const key of Object.keys(record)) keys.add(key)
  return [...keys]
})
const appendix = computed(() => props.report.appendix)
</script>

<template>
  <article class="paper rp" :class="{ 'rp-compact': compact }">
    <!-- 封面 -->
    <header class="rp-head">
      <div class="rp-brand">
        <BrandMark :size="30" compact />
        <span class="rp-brand-name">慧眼识标</span>
        <span class="rp-rt">风险分析报告</span>
        <button
          type="button"
          class="rp-compact-toggle no-print"
          data-testid="compact-toggle"
          :aria-pressed="compact"
          @click="compact = !compact"
        >
          {{ compact ? '完整模式' : '紧凑模式' }}
        </button>
      </div>
      <h1 class="rp-h1">{{ report.project.name }}</h1>
      <div class="rp-meta">
        <div v-for="item in metaItems" :key="item.label">
          <span>{{ item.label }}</span>
          <b>{{ item.value }}</b>
        </div>
      </div>
    </header>

    <!-- 评级结论 -->
    <section class="rp-verdict" :class="tone">
      <div class="rp-grade">
        <span>项目风险等级</span>
        <b>{{ report.grade }}</b>
      </div>
      <div class="rp-verdict-main">
        <div class="hd">{{ report.rating_headline || report.issues[0]?.conclusion || report.summary.paragraphs[0] || '—' }}</div>
        <div v-if="report.rating_reason" class="wy">定级依据：{{ report.rating_reason }}</div>
      </div>
    </section>

    <!-- 关键数字 -->
    <div class="rp-kpis">
      <div v-for="kpi in kpis" :key="kpi.label" class="rp-kpi">
        <b class="num">{{ kpi.value }}</b>
        <span>{{ kpi.label }}</span>
      </div>
    </div>

    <!-- 一、分析摘要 -->
    <section id="rp-summary" class="rp-sec">
      <h2>一、分析摘要</h2>
      <div class="rp-two">
        <ol v-if="points.length" class="rp-ol">
          <li v-for="(point, index) in points" :key="index">
            <i class="num">{{ index + 1 }}</i>
            <div>
              {{ noRefs(point.text) }}
              <div v-if="referenceTargets(point).length" class="rp-refs">
                依据：
                <template v-for="(target, targetIndex) in referenceTargets(point)" :key="target.id">
                  <a :href="`#${findingAnchor(target.id)}`" @click.prevent="openFinding(target.id)">线索 {{ target.n }}</a>
                  <span v-if="targetIndex < referenceTargets(point).length - 1">、</span>
                </template>
              </div>
              <div v-else-if="point.clues.length || point.finding_ids?.length" class="rp-refs rp-refs-unresolved">
                依据：历史引用存在歧义或目标已不存在，未作猜测
              </div>
            </div>
          </li>
        </ol>
        <div v-else class="rp-summary-text">
          <p v-for="(paragraph, index) in summaryParagraphs" :key="index">{{ paragraph }}</p>
          <p v-if="!summaryParagraphs.length" class="rp-empty">本次分析没有形成摘要文字。</p>
        </div>
        <aside class="rp-side">
          <h3>{{ report.summary.clue_count }} 条线索的结论构成</h3>
          <div class="rp-stackbar" aria-hidden="true">
            <i v-for="seg in gradeSegs" :key="seg.grade" :class="seg.tone" :style="{ width: `${(seg.n / Math.max(1, gradeTotal)) * 100}%` }" />
          </div>
          <ul>
            <li v-for="seg in gradeSegs" :key="seg.grade">
              <i class="rp-dot" :class="seg.tone" aria-hidden="true" />{{ seg.label }}
              <b class="num">{{ seg.n }} 条</b>
            </li>
          </ul>
        </aside>
      </div>
      <div v-if="categoryRows.length || bidderRows.length" class="rp-charts">
        <div class="rp-chart">
          <h3>按问题类型</h3>
          <ul>
            <li v-for="row in categoryRows" :key="row.name">
              <span :title="row.name">{{ row.name }}</span>
              <span class="track"><i :style="{ width: `${Math.round((row.count / maxCategory) * 100)}%` }" /></span>
              <b class="num">{{ row.count }}</b>
            </li>
          </ul>
        </div>
        <div class="rp-chart">
          <h3>按投标人涉及的线索数</h3>
          <ul>
            <li v-for="row in bidderRows" :key="row.name">
              <span :title="row.name">{{ shortName(row.name) }}</span>
              <span class="track"><i :style="{ width: `${Math.round((row.count / maxBidder) * 100)}%` }" /></span>
              <b class="num">{{ row.count }}</b>
            </li>
          </ul>
        </div>
      </div>
    </section>

    <!-- 二、线索清单 -->
    <section id="rp-clues" class="rp-sec">
      <h2>二、线索清单</h2>
      <p v-if="!groups.length" class="rp-empty">本次分析没有形成线索。</p>
      <template v-for="group in groups" :key="group.name">
        <details class="rp-category" :open="!compact || expandedCategories.has(group.name)">
          <summary class="rp-sub">{{ group.name }}<span class="n num">{{ group.items.length }} 条</span></summary>
          <div class="rp-tbl-wrap">
          <table class="rp-table rp-clue-table">
            <colgroup>
              <col />
              <col style="width: 86px" />
              <col style="width: 86px" />
            </colgroup>
            <thead>
              <tr>
                <th>线索、判断理由与原始证据</th>
                <th>等级</th>
                <th>复核</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="{ clue, n } in group.items" :id="findingAnchor(clue.id)" :key="clue.id" class="rp-finding">
                <td>
                  <span class="rp-clue-id">线索 {{ n }} · {{ clue.category_name }}</span>
                  <b class="rp-clue-title" :title="clue.title">{{ compact ? shortTitle(clue.title) : clue.title }}</b>
                  <details class="rp-reason">
                    <summary>事实、依据与建议</summary>
                    <dl>
                      <div v-if="clue.reason || clue.fact"><dt>判断理由</dt><dd>{{ clue.reason || clue.fact }}</dd></div>
                      <div v-if="clue.other_explanations"><dt>其他合理解释</dt><dd>{{ clue.other_explanations }}</dd></div>
                      <div v-if="clue.suggestion"><dt>核实建议</dt><dd>{{ clue.suggestion }}</dd></div>
                      <div v-if="clue.basis"><dt>规则依据</dt><dd>{{ clue.basis }}</dd></div>
                      <div v-if="clue.model_reason">
                        <dt>智能体意见</dt>
                        <dd>
                          <span v-if="clue.model_opinion" class="rp-opinion">{{ clue.model_opinion }}<template v-if="clue.model_confidence != null"> {{ clue.model_confidence }}</template></span>
                          {{ clue.model_reason }}
                          <span v-if="clue.fusion_decision" class="rp-fusion">（{{ clue.fusion_decision }}）</span>
                        </dd>
                      </div>
                    </dl>
                  </details>
                  <div v-if="clue.evidence.length" class="rp-pairs">
                    <figure v-for="item in clue.evidence" :key="item.id" class="rp-evidence-item">
                      <figcaption>
                        <b>{{ item.bidder_name ?? '材料' }}</b>
                        <span :title="item.file_name">{{ item.file_name }}</span>
                        <span>{{ item.page_no ? `第 ${item.page_no} 页` : '文档属性' }}</span>
                      </figcaption>
                      <blockquote>{{ item.quote }}</blockquote>
                    </figure>
                  </div>
                </td>
                <td><GradePill :grade="clue.grade" /></td>
                <td class="rp-review-status">
                  {{ REVIEW_LABEL[clue.review_status] ?? '待复核' }}
                  <p v-if="clue.review_note">{{ clue.review_note }}</p>
                </td>
              </tr>
            </tbody>
          </table>
          </div>
        </details>
      </template>
    </section>

    <!-- 三、关联图谱 -->
    <section id="rp-relations" class="rp-sec">
      <h2>三、关联图谱</h2>
      <div v-if="groupRows.length" class="rp-groups">
        <details
          v-for="row in groupRows"
          :key="row.id"
          class="rp-group"
          :open="!compact || expandedRelations.has(row.id)"
        >
          <summary>
            <span class="rp-group-full" :title="row.full">{{ row.full }}</span>
            <GradePill :grade="row.grade" />
            <span class="n num">{{ row.clues }} 条</span>
          </summary>
          <div class="rp-group-body">
            <div class="rp-group-short">主体简称：{{ row.parties }}</div>
            <p>{{ row.chain }}</p>
            <ul v-if="row.items.length" class="rp-group-clues">
              <li v-for="item in row.items" :key="item.id">
                <a :href="`#${findingAnchor(item.id)}`" :title="item.title" @click.prevent="openFinding(item.id)">{{ item.short }}</a>
              </li>
            </ul>
            <p v-if="row.next"><b>下一步核实：</b>{{ row.next }}</p>
          </div>
        </details>
      </div>

      <template v-if="relationRows.length">
        <p v-if="report.relation_note" class="rp-relation-note">{{ report.relation_note }}</p>
        <section v-for="section in relationSections" :key="section.type" class="rp-relation-section">
          <h3 class="rp-sub">{{ section.type }}<span class="n num">{{ section.rows.length }} 条</span></h3>
          <div class="rp-tbl-wrap">
            <table class="rp-table">
              <thead>
                <tr>
                  <th v-for="column in relationColumns" :key="column">{{ column }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, index) in section.rows" :key="index">
                  <td v-for="column in relationColumns" :key="column">{{ row[column] }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
      <p v-if="!groupRows.length && !relationRows.length" class="rp-empty">已查范围内未发现关联关系。</p>
    </section>

    <!-- 四、未分析事项 -->
    <section id="rp-unanalysed" class="rp-sec">
      <h2>四、未分析事项</h2>
      <div v-if="unanalysed.length" class="rp-tbl-wrap">
        <table class="rp-table">
          <thead>
            <tr>
              <th style="width: 180px">特征</th>
              <th>缺什么</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in unanalysed" :key="item.name">
              <td>{{ item.name }}</td>
              <td>{{ item.reason }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="rp-empty">本次覆盖的事项均已完成分析。</p>
    </section>

    <!-- 五、复核记录 -->
    <section id="review" class="rp-sec">
      <h2>五、复核记录</h2>
      <template v-if="reviewRecords.length">
        <div class="rp-tbl-wrap">
          <table class="rp-table">
            <thead>
              <tr>
                <th v-for="column in reviewColumns" :key="column">{{ column }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(record, index) in reviewRecords" :key="index">
                <td v-for="column in reviewColumns" :key="column">{{ record[column] }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <div v-else class="rp-call">
        <b>尚无复核记录</b>
        <p>本次分析共 {{ report.summary.clue_count }} 条线索，{{ kpis[3]!.value }} 条待复核；封面复核人状态为“{{ cover?.reviewer ?? '尚未复核' }}”。</p>
        <span>人工复核需填写理由和意见，提交后保留复核人、时间及历史记录。</span>
      </div>

      <details class="rp-appendix">
        <summary>另附运行记录单、证据索引与版本信息</summary>
        <dl>
          <div><dt>运行编号</dt><dd>{{ report.run_id }}</dd></div>
          <div><dt>生成时间</dt><dd>{{ formatTime(report.generated_at) }}</dd></div>
          <div v-if="appendix?.rules_version"><dt>规则版本</dt><dd>{{ appendix.rules_version }}</dd></div>
          <div v-if="appendix?.law_versions?.length"><dt>法规依据</dt><dd>{{ appendix.law_versions.join('；') }}</dd></div>
          <div v-if="props.report.process?.length"><dt>分析过程</dt><dd>{{ report.process!.map((step) => step.name).join(' → ') }}</dd></div>
          <div v-if="appendix?.evidence_index?.length"><dt>证据索引</dt><dd>{{ appendix.evidence_index.length }} 条（详见导出的 Word / PDF 报告附录）</dd></div>
        </dl>
      </details>
    </section>

    <footer class="rp-foot">
      <span>线索不是认定结论。是否构成围标串标，由招标人与监管部门认定。</span>
      <span>生成于 {{ formatTime(report.generated_at) }}</span>
    </footer>
  </article>
</template>

<style scoped>
.paper {
  width: 100%;
  max-width: 1080px;
  margin: 24px auto 0;
  padding: 0 0 36px;
  background: #fff;
  border: 1px solid #e1e6ee;
  box-shadow: 0 15px 45px -24px rgba(19, 33, 62, 0.32);
}
.rp-head {
  padding: 32px 58px 30px;
  border-bottom: 2px solid var(--primary);
  background: #fff;
  color: #172035;
}
.rp-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--primary);
  font-size: 16px;
  font-weight: 600;
}
.rp-brand-name {
  line-height: 1;
}
.rp-rt {
  margin-left: auto;
  color: #59677e;
  font-size: 14px;
  font-weight: 400;
}
.rp-compact-toggle {
  padding: 4px 9px;
  border: 1px solid #d7dee8;
  border-radius: 5px;
  background: #fff;
  color: #52647d;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.rp-h1 {
  margin-top: 34px;
  color: #172035;
  font-size: 32px;
  font-weight: 600;
  line-height: 1.45;
  letter-spacing: -0.015em;
}
.rp-meta {
  display: grid;
  grid-template-columns: 0.8fr 0.8fr 1fr 0.8fr 1fr 1.4fr;
  gap: 20px;
  margin-top: 22px;
  padding: 16px 0 4px;
  border-top: 1px solid #e0e5ed;
}
.rp-meta span {
  display: block;
  color: #6b7890;
  font-size: 12px;
}
.rp-meta b {
  display: block;
  margin-top: 4px;
  color: #28374e;
  font-size: 14px;
  font-weight: 500;
}
.rp-verdict {
  display: grid;
  grid-template-columns: 174px minmax(0, 1fr);
  margin: 26px 48px 0;
  overflow: hidden;
  border: 1px solid #dfe4eb;
  border-radius: 10px;
  background: #f7f8fa;
}
.rp-grade {
  padding: 22px 24px;
}
.rp-grade span {
  display: block;
  color: #788397;
  font-size: 12px;
}
.rp-grade b {
  display: block;
  margin-top: 2px;
  color: var(--tone-high);
  font-size: 30px;
  line-height: 1.4;
  font-weight: 600;
}
.rp-verdict.tone-suspect .rp-grade b {
  color: var(--tone-suspect);
}
.rp-verdict.tone-watch .rp-grade b {
  color: var(--tone-watch);
}
.rp-verdict.tone-ok .rp-grade b {
  color: var(--tone-ok);
}
.rp-verdict.tone-pending .rp-grade b {
  color: var(--tone-pending);
}
.rp-verdict-main {
  padding: 22px 26px;
  border-left: 1px solid #e1e6ed;
}
.rp-verdict .hd {
  font-size: 19px;
  font-weight: 600;
  line-height: 1.6;
}
.rp-verdict .wy {
  margin-top: 6px;
  color: #465365;
  font-size: 13px;
  line-height: 1.65;
}
.rp-kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 24px 48px 0;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
}
.rp-kpi {
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 8px;
  padding: 15px 12px;
}
.rp-kpi + .rp-kpi {
  border-left: 1px solid var(--border);
}
.rp-kpi b {
  font-size: 26px;
  line-height: 1;
  font-weight: 600;
}
.rp-kpi span {
  color: #667386;
  font-size: 12px;
}
.rp-sec {
  margin: 38px 48px 0;
  scroll-margin-top: 16px;
}
.rp-sec h2 {
  margin-bottom: 17px;
  padding-bottom: 10px;
  border-bottom: 1px solid #cbd2dc;
  color: #17202e;
  font-size: 19px;
  font-weight: 600;
}
.rp-two {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 258px;
  gap: 34px;
  align-items: start;
}
.rp-ol li {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 12px;
  padding: 9px 0;
  font-size: 14px;
  line-height: 1.75;
}
.rp-ol li + li {
  border-top: 1px solid var(--border);
}
.rp-ol i {
  display: grid;
  width: 22px;
  height: 22px;
  margin-top: 3px;
  place-items: center;
  border-radius: 50%;
  background: var(--primary-soft);
  color: var(--primary);
  font-size: 12px;
  font-style: normal;
  font-weight: 600;
}
.rp-refs {
  margin-top: 3px;
  color: #667386;
  font-size: 12px;
}
.rp-refs a {
  color: var(--primary);
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.rp-refs-unresolved {
  color: #7a6a55;
}
.rp-finding {
  scroll-margin-top: 20px;
}
.rp-finding:target {
  background: #f3f6fb;
  box-shadow: inset 3px 0 0 var(--primary);
}
.rp-summary-text p {
  color: #465365;
  font-size: 14px;
  line-height: 1.8;
}
.rp-summary-text p + p {
  margin-top: 8px;
}
.rp-side {
  padding-left: 26px;
  border-left: 1px solid var(--border);
}
.rp-side h3 {
  margin-bottom: 13px;
  font-size: 14px;
  font-weight: 600;
}
.rp-stackbar {
  display: flex;
  height: 18px;
  margin-bottom: 13px;
  overflow: hidden;
  background: var(--muted);
}
.rp-stackbar i {
  display: block;
  height: 100%;
}
.rp-stackbar i.high {
  background: var(--tone-high-solid);
}
.rp-stackbar i.suspect {
  background: var(--tone-suspect-solid);
}
.rp-stackbar i.watch {
  background: var(--tone-watch-solid);
}
.rp-stackbar i.ok {
  background: var(--tone-ok-solid);
}
.rp-stackbar i.none {
  background: var(--tone-pending-solid);
}
.rp-side ul {
  display: grid;
  gap: 7px;
}
.rp-side li {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #465365;
  font-size: 12px;
}
.rp-side li b {
  margin-left: auto;
  color: #17202e;
}
.rp-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}
.rp-dot.high {
  background: var(--tone-high-solid);
}
.rp-dot.suspect {
  background: var(--tone-suspect-solid);
}
.rp-dot.watch {
  background: var(--tone-watch-solid);
}
.rp-dot.ok {
  background: var(--tone-ok-solid);
}
.rp-dot.none {
  background: var(--tone-pending-solid);
}
.rp-charts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 42px;
  margin-top: 26px;
}
.rp-chart h3 {
  margin-bottom: 14px;
  font-size: 14px;
  font-weight: 600;
}
.rp-chart ul {
  display: grid;
  gap: 11px;
}
.rp-chart li {
  display: grid;
  grid-template-columns: 86px minmax(0, 1fr) 24px;
  gap: 12px;
  align-items: center;
  color: #465365;
  font-size: 12px;
}
.rp-chart li > span:first-child {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rp-chart .track {
  display: block;
  height: 9px;
  overflow: hidden;
  border-radius: 2px;
  background: var(--muted);
}
.rp-chart .track i {
  display: block;
  height: 100%;
  border-radius: 2px;
  background: #3a67cf;
}
.rp-chart li b {
  text-align: right;
  font-size: 13px;
}
.rp-sub {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 24px 0 9px;
  color: #17202e;
  font-size: 15px;
  font-weight: 600;
}
.rp-sub .n {
  padding: 1px 7px;
  border-radius: 4px;
  background: var(--muted);
  color: #465365;
  font-size: 12px;
  font-weight: 500;
}
.rp-tbl-wrap {
  overflow-x: auto;
  border: 1px solid var(--border);
}
.rp-table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
  font-size: 12px;
  line-height: 1.65;
}
.rp-table th {
  padding: 8px 11px;
  background: #f7f8fa;
  color: #667386;
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}
.rp-table td {
  padding: 10px 11px;
  border-top: 1px solid var(--border);
  color: #465365;
  vertical-align: top;
}
.rp-table th.r,
.rp-table td.r {
  text-align: right;
}
.rp-clue-table td:first-child {
  color: #17202e;
}
.rp-clue-id {
  display: block;
  margin-bottom: 7px;
  color: #64758d;
  font-size: 12px;
}
.rp-clue-title {
  display: block;
  margin-bottom: 10px;
  color: #273952;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.65;
}
.rp-reason {
  margin: 10px 0 13px;
}
.rp-reason summary {
  color: var(--primary);
  font-size: 13px;
  cursor: pointer;
}
.rp-reason dl {
  margin-top: 12px;
  padding: 9px 12px;
  border: 1px solid #e1e7ef;
  background: #f7f9fc;
}
.rp-reason dl > div {
  display: grid;
  grid-template-columns: 96px 1fr;
  gap: 12px;
  padding: 7px 0;
  font-size: 13px;
  line-height: 1.7;
}
.rp-reason dl > div + div {
  border-top: 1px solid #e8edf3;
}
.rp-reason dt {
  color: #73839b;
}
.rp-reason dd {
  margin: 0;
  color: #40536e;
}
.rp-opinion {
  display: inline-block;
  margin-right: 4px;
  padding: 0 6px;
  border: 1px solid var(--gold-border);
  border-radius: 3px;
  background: var(--gold-soft);
  color: var(--gold-strong);
  font-size: 12px;
}
.rp-fusion {
  color: #73839b;
}
.rp-pairs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}
.rp-evidence-item {
  margin: 0;
  border: 1px solid #e1e6ee;
  border-top: 2px solid #d7dfea;
  border-radius: 6px;
  background: #fff;
}
.rp-evidence-item figcaption {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 10px;
  padding: 9px 11px;
  border-bottom: 1px solid #e3e8f0;
  background: #f7f9fc;
  color: #6b7b92;
  font-size: 12px;
}
.rp-evidence-item figcaption b {
  width: 100%;
  color: #2f4667;
  font-weight: 500;
}
.rp-evidence-item blockquote {
  margin: 0;
  padding: 11px;
  color: #3d4e69;
  font-size: 13px;
  line-height: 1.8;
  overflow-wrap: anywhere;
}
.rp-review-status {
  color: #65748b;
  font-size: 13px;
}
.rp-review-status p {
  margin-top: 4px;
  color: #667386;
  font-size: 12px;
}
.rp-groups {
  display: grid;
  gap: 9px;
}
.rp-group {
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
}
.rp-group > summary {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  cursor: pointer;
}
.rp-group-full {
  min-width: 0;
  flex: 1;
  color: #263a55;
  font-size: 14px;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.rp-group > summary .n {
  color: #667386;
  font-size: 12px;
  white-space: nowrap;
}
.rp-group-body {
  padding: 0 14px 14px;
  color: #465365;
  font-size: 13px;
  line-height: 1.75;
}
.rp-group-short {
  margin-bottom: 5px;
  color: #73839b;
  font-size: 12px;
}
.rp-group-clues {
  display: grid;
  gap: 4px;
  margin: 9px 0;
  padding-left: 18px;
  list-style: disc;
}
.rp-group-clues a {
  color: var(--primary);
}
.rp-relation-section {
  margin-top: 18px;
}
.rp-compact .rp-charts {
  display: none;
}
.rp-compact .rp-sec {
  margin-top: 28px;
}
.rp-relation-note {
  margin: 18px 0 0;
  color: #6e7c90;
  font-size: 13px;
}
.rp-call {
  padding: 15px 18px;
  border: 1px solid var(--border);
  border-radius: 5px;
  background: var(--muted);
  color: #465365;
  font-size: 13px;
  line-height: 1.75;
}
.rp-call b {
  display: block;
  color: #384a65;
  font-size: 15px;
}
.rp-call p {
  margin-top: 10px;
}
.rp-call span {
  display: block;
  margin-top: 8px;
  color: #748298;
}
.rp-appendix {
  margin-top: 16px;
}
.rp-appendix summary {
  color: var(--primary);
  font-size: 13px;
  cursor: pointer;
}
.rp-appendix dl {
  margin-top: 12px;
  padding: 9px 12px;
  border: 1px solid #e1e7ef;
  background: #f7f9fc;
}
.rp-appendix dl > div {
  display: grid;
  grid-template-columns: 96px 1fr;
  gap: 12px;
  padding: 7px 0;
  font-size: 13px;
  line-height: 1.7;
}
.rp-appendix dt {
  color: #73839b;
}
.rp-appendix dd {
  margin: 0;
  color: #40536e;
  overflow-wrap: anywhere;
}
.rp-empty {
  color: #667386;
  font-size: 13px;
}
.rp-foot {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  margin: 38px 48px 0;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  color: #667386;
  font-size: 12px;
}
@media (max-width: 900px) {
  .rp-head {
    padding: 24px 22px;
  }
  .rp-meta {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .rp-verdict,
  .rp-kpis,
  .rp-sec,
  .rp-foot {
    margin-right: 20px;
    margin-left: 20px;
  }
  .rp-two,
  .rp-charts {
    grid-template-columns: 1fr;
    gap: 20px;
  }
  .rp-side {
    padding-top: 12px;
    padding-left: 0;
    border-top: 1px solid var(--border);
    border-left: 0;
  }
  .rp-pairs {
    grid-template-columns: 1fr;
  }
  .rp-foot {
    flex-direction: column;
  }
}
@media print {
  @page {
    size: A4 portrait;
    margin: 12mm 12mm 14mm;
  }
  .paper {
    max-width: none;
    margin: 0;
    border: 0;
    box-shadow: none;
    print-color-adjust: exact;
    -webkit-print-color-adjust: exact;
  }
  .rp-head,
  .rp-sec,
  .rp-verdict,
  .rp-kpis,
  .rp-foot {
    margin-right: 0;
    margin-left: 0;
    padding-right: 0;
    padding-left: 0;
  }
  .rp-verdict {
    margin-top: 16px;
    padding: 0;
  }
  .rp-compact-toggle {
    display: none;
  }
  .rp-table {
    min-width: 0;
    font-size: 10px;
  }
  .rp-finding,
  .rp-group,
  .rp-relation-section {
    break-inside: avoid;
  }
  details:not([open]) > :not(summary) {
    display: block !important;
  }
  .rp-category > summary,
  .rp-group > summary,
  .rp-reason > summary,
  .rp-appendix > summary {
    list-style: none;
  }
}

/* 可读性升级：正文、表格与依据区加大字号和行距，报告一屏读起来更清楚 */
.rp-sec { margin-top: 44px; }
.rp-sec h2 { margin-bottom: 20px; padding-bottom: 12px; font-size: 21px; }
.rp-verdict .hd { font-size: 21px; line-height: 1.65; }
.rp-verdict .wy { margin-top: 10px; font-size: 14px; line-height: 1.75; }
.rp-meta b { font-size: 15px; }
.rp-ol li { padding: 12px 0; font-size: 15px; line-height: 1.85; }
.rp-ol i { width: 24px; height: 24px; font-size: 13px; }
.rp-refs { margin-top: 6px; font-size: 13px; }
.rp-side li { font-size: 13px; }
.rp-chart li { font-size: 13px; }
.rp-chart h3, .rp-side h3 { font-size: 15px; }
.rp-chart li b { font-size: 14px; }
.rp-sub { font-size: 16px; }
.rp-table { font-size: 13px; line-height: 1.75; }
.rp-table th { padding: 10px 12px; }
.rp-table td { padding: 12px; }
.rp-table tbody tr:nth-child(even) { background: #fafbfd; }
.rp-clue-title { font-size: 15px; line-height: 1.7; }
.rp-reason summary { font-size: 14px; }
.rp-reason dl > div { font-size: 14px; line-height: 1.75; }
.rp-evidence-item blockquote { font-size: 14px; line-height: 1.85; }
.rp-review-status { font-size: 14px; }
.rp-group > summary { padding-top: 4px; padding-bottom: 4px; }
.rp-group-full { font-size: 15px; }
.rp-group-body { font-size: 14px; line-height: 1.8; }
.rp-group-short { font-size: 13px; }
.rp-call { padding: 18px 20px; font-size: 14px; line-height: 1.8; }
.rp-call b { font-size: 16px; }
.rp-appendix dl > div { font-size: 14px; line-height: 1.75; }
.rp-foot { margin-top: 40px; padding-top: 16px; font-size: 12px; }
@media (max-width: 760px) {
  .rp-sec { margin-top: 32px; }
  .rp-ol li { font-size: 14px; }
  .rp-table { font-size: 12px; }
}
</style>
