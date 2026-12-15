<script setup lang="ts">
/**
 * 全部线索：按问题类型归纳成组，每组给出线索数与这一类的看点；
 * 每条线索一行：标题、证据摘录、涉及投标人、结论、规则等级与智能体意见分别呈现，
 * 展开可看全部证据原文，点“查看依据”打开完整证据与复核抽屉。
 */
import { Columns2 } from '@lucide/vue'
import { computed } from 'vue'

import GradePill from '@/components/common/GradePill.vue'
import { categoryLabel } from '@/lib/grades'
import { shortNames } from '@/lib/names'
import type { Clue, RiskGrade } from '@/lib/types/analysis'

const props = defineProps<{ clues: Clue[] }>()
const emit = defineEmits<{ clue: [clueId: string] }>()

const ABOUT: Record<string, string> = {
  B1: '作者、公司属性、创建时间、编辑会话、制作机器码、上传地址等制作痕迹',
  B2: '授权代表、项目负责人及联系电话是否交叉一致',
  B3: '自主编写内容是否出现逐字相同或高度相似段落',
  B4: '一份投标文件里是否出现另一家的公司名称',
  B10: '保证金是否从同一账户转出',
  B6: '股东、高管等主体信息是否交叉',
  B5: '专家打分是否异常偏离，或打分合计不一致',
  B7: '报价与响应是否指向事先约定的中标人',
  B8: '同一组合是否跨项目反复出现并伴随异常报价',
}
const TENDER_ABOUT: Record<string, string> = {
  A1: '是否直接或变相对外地企业进入本地市场设置阻碍',
  A2: '是否限定投标人所在行业或限制其他行业参与竞争',
  A3: '是否设置规模、财务、业绩等不合理限制',
  A4: '是否非法限定投标人的所有制或组织形式',
  A5: '是否指向、限定或指定特定投标人、特定产品',
  A6: '是否设置与项目实施不必要或无关的评审标准',
  A7: '是否以其他不合理条件限制或排斥潜在投标人',
}

const shortOf = computed(() => {
  const nodes = new Map<string, { id: string; label: string }>()
  for (const clue of props.clues) {
    for (const item of clue.evidence) {
      if (item.bidder_id && !nodes.has(item.bidder_id)) nodes.set(item.bidder_id, { id: item.bidder_id, label: item.bidder_name ?? item.bidder_id })
    }
  }
  return shortNames([...nodes.values()])
})

function cleanTitle(title: string): string {
  return title.replace(/（[^（）]*(?:公司|集团|中心|研究院|事务所)[^（）]*）\s*$/, '').trim() || title
}
function whoOf(clue: Clue): string {
  const names = [...new Set(clue.evidence.map((item) => item.bidder_id).filter((id): id is string => Boolean(id)))]
  if (!names.length) return '全部投标人'
  return names.map((id) => shortOf.value[id] ?? id).join('、')
}
function excerpt(clue: Clue): string {
  const first = clue.evidence[0]
  return (first?.quote || clue.fact || clue.title).replace(/\s+/g, ' ').trim()
}
const REVIEW_LABEL: Record<string, string> = { pending: '待复核', confirmed: '已确认', excluded: '已排除', to_verify: '待核' }
const VERDICT_LABEL: Record<string, string> = { 支持: '支持', 推翻: '削弱', 存疑: '不足以判断' }

const groups = computed(() => {
  const map = new Map<string, { key: string; name: string; about: string; clues: Clue[] }>()
  for (const clue of props.clues) {
    const key = clue.category
    const entry = map.get(key) ?? { key, name: categoryLabel(key), about: ABOUT[key] ?? TENDER_ABOUT[key] ?? '', clues: [] }
    entry.clues.push(clue)
    map.set(key, entry)
  }
  return [...map.values()].sort((a, b) => b.clues.length - a.clues.length)
})

const indexOf = new Map<string, number>()
const numbered = computed(() => {
  indexOf.clear()
  props.clues.forEach((clue, index) => indexOf.set(clue.id, index + 1))
  return groups.value.map((group) => ({
    ...group,
    rows: group.clues.map((clue) => ({ clue, n: indexOf.get(clue.id) ?? 0 })),
  }))
})
</script>

<template>
  <div class="clues-wrap">
    <table class="clues-table">
      <colgroup>
        <col style="width: 43%" />
        <col style="width: 17%" />
        <col style="width: 12%" />
        <col style="width: 19%" />
        <col style="width: 90px" />
      </colgroup>
      <thead>
        <tr>
          <th>线索与证据摘录</th>
          <th>涉及投标人</th>
          <th>结论</th>
          <th>智能体意见</th>
          <th class="r">操作</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="group in numbered" :key="group.key">
          <tr class="cat">
            <td colspan="5">
              <b>{{ group.name }}</b>
              <span>{{ group.about }}</span>
              <span class="num count">{{ group.rows.length }} 条</span>
            </td>
          </tr>
          <tr v-for="{ clue, n } in group.rows" :id="`c${n}`" :key="clue.id">
            <td>
              <span class="cid num">线索 {{ n }}</span>
              <span class="t">{{ cleanTitle(clue.title) }}</span>
              <details class="clue-evidence">
                <summary>{{ excerpt(clue) }}</summary>
                <div>
                  <figure v-for="item in clue.evidence" :key="item.id">
                    <b>{{ item.bidder_name ?? '材料' }} · {{ item.file_name }} · {{ item.page_no ? `第 ${item.page_no} 页` : '文档属性' }}</b>
                    <blockquote>{{ item.quote }}</blockquote>
                  </figure>
                  <p v-if="clue.reason || clue.inference"><b>判断理由：</b>{{ clue.reason || clue.inference }}</p>
                  <p v-if="clue.other_explanations"><b>其他合理解释：</b>{{ clue.other_explanations }}</p>
                  <p v-if="clue.suggestion"><b>核实建议：</b>{{ clue.suggestion }}</p>
                </div>
              </details>
            </td>
            <td class="who">{{ whoOf(clue) }}</td>
            <td>
              <GradePill :grade="clue.grade as RiskGrade" />
              <span class="review-state">{{ REVIEW_LABEL[clue.review.verdict] ?? '待复核' }}</span>
            </td>
            <td>
              <span v-if="clue.model_opinion" class="opinion-chip">
                <i aria-hidden="true" />
                {{ VERDICT_LABEL[clue.model_opinion] ?? clue.model_opinion }} {{ clue.model_confidence != null ? clue.model_confidence : '' }}
              </span>
              <span v-else class="rule-only">仅规则结论</span>
              <details v-if="clue.model_reason || clue.fusion_decision" class="model-reason">
                <summary>依据</summary>
                <p v-if="clue.model_reason">{{ clue.model_reason }}</p>
                <small v-if="clue.fusion_decision">{{ clue.fusion_decision }}</small>
              </details>
            </td>
            <td class="op">
              <button type="button" class="op-btn" @click="emit('clue', clue.id)">
                <Columns2 :size="13" :stroke-width="1.75" aria-hidden="true" />
                查看依据
              </button>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.clues-wrap {
  overflow-x: auto;
}
.clues-table {
  width: 100%;
  min-width: 820px;
  border-collapse: collapse;
  table-layout: fixed;
}
.clues-table th {
  padding: 10px 14px;
  border-bottom: 1px solid var(--border);
  background: #f7f8fa;
  color: #667386;
  font-size: 12px;
  font-weight: 500;
  text-align: left;
}
.clues-table th.r,
.clues-table td.op {
  text-align: right;
}
.clues-table td {
  padding: 13px 14px;
  border-bottom: 1px solid #e6e9ee;
  font-size: 13px;
  vertical-align: middle;
}
.clues-table .cat td {
  padding: 10px 14px;
  border-top: 1px solid #d7dde6;
  background: #f0f3f7;
}
.clues-table .cat b {
  margin-right: 8px;
  font-size: 13px;
}
.clues-table .cat span {
  color: #667386;
  font-size: 12px;
}
.clues-table .cat .count {
  float: right;
  color: #465365;
}
.cid {
  display: block;
  margin-bottom: 3px;
  color: #667386;
  font-size: 12px;
}
.t {
  display: block;
  color: #17202e;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.55;
}
.clue-evidence summary {
  margin-top: 4px;
  overflow: hidden;
  color: #667386;
  font-size: 12px;
  line-height: 1.6;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}
.clue-evidence[open] summary {
  white-space: normal;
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
.who {
  color: #465365;
  line-height: 1.6;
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
.op-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 9px;
  border: 1px solid #cbd2dc;
  border-radius: 5px;
  background: #fff;
  color: #465365;
  font-size: 12px;
  white-space: nowrap;
  cursor: pointer;
  transition: border-color 0.15s ease, color 0.15s ease;
}
.op-btn:hover {
  border-color: var(--primary);
  color: var(--primary);
}
</style>
