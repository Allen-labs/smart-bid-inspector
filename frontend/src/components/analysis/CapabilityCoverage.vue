<script setup lang="ts">
/**
 * 能力覆盖：五条产品能力在本项目里的实际状态。
 * 每一条都回答：用上了没有、证据/结果在哪里、缺什么。点了去对应位置。
 * 数据全部来自本项目的分析结果，不写样例，也不写“敬请期待”。
 */
import { ArrowRight, Check, CircleAlert, CircleSlash2 } from '@lucide/vue'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import type { AnalysisResult, MaterialBoard } from '@/lib/types/analysis'

const props = defineProps<{
  projectId: string
  analysis: AnalysisResult | null
  materials: MaterialBoard | null
  /** 招标文件体检的结论：没有体检过为 null */
  tenderChecked: boolean
}>()

const router = useRouter()

type State = 'used' | 'partial' | 'missing'

interface Capability {
  key: string
  name: string
  state: State
  /** 一句话：现在是什么情况 */
  note: string
  /** 点了去哪 */
  to: string
  action: string
}

const STATE_META: Record<State, { label: string; tone: string; icon: typeof Check }> = {
  used: { label: '已用上', tone: 'text-grade-ok', icon: Check },
  partial: { label: '部分用上', tone: 'text-grade-suspect', icon: CircleAlert },
  missing: { label: '还没用上', tone: 'text-muted-foreground', icon: CircleSlash2 },
}

const capabilities = computed<Capability[]>(() => {
  const analysis = props.analysis
  const materialRoles = new Set((props.materials?.sections ?? []).filter((section) => section.items.length > 0).map((section) => section.role))
  const analysed = (analysis?.categories ?? []).filter((item) => item.status === 'analysed').length
  const unanalysed = (analysis?.categories ?? []).filter((item) => item.status === 'unanalysed')
  const groups = analysis?.groups.length ?? 0
  const clues = analysis?.groups.reduce((sum, group) => sum + group.clue_count, 0) ?? 0

  return [
    {
      key: 'tender',
      name: '招标文件体检',
      state: props.tenderChecked ? 'used' : materialRoles.has('tender') ? 'partial' : 'missing',
      note: props.tenderChecked
        ? '已体检过，排他条款与修改建议在材料页的招标文件旁'
        : materialRoles.has('tender')
          ? '招标文件已上传，还没有体检过'
          : '还没有上传招标文件',
      to: `/projects/${props.projectId}/materials`,
      action: props.tenderChecked ? '看体检结论' : '去体检',
    },
    {
      key: 'analysis',
      name: '围标串标分析',
      state: analysis ? (unanalysed.length === 0 ? 'used' : 'partial') : materialRoles.has('bid') ? 'partial' : 'missing',
      note: analysis
        ? `已分析 ${analysed} 类特征，命中 ${clues} 条线索，聚成 ${groups} 个关联组${unanalysed.length ? `；${unanalysed.length} 类未分析` : ''}`
        : materialRoles.has('bid')
          ? '投标文件已上传，还没有开始分析'
          : '还没有上传投标文件',
      to: `/projects/${props.projectId}/analysis`,
      action: '看分析结果',
    },
    {
      key: 'rules',
      name: '规则库与智能体',
      state: analysis?.judgement ? 'used' : analysis ? 'partial' : 'missing',
      note: analysis?.judgement
        ? `模型逐条判断了 ${analysis.judgement.supported + analysis.judgement.overruled + analysis.judgement.doubtful} 条线索，与规则等级并排留痕`
        : analysis
          ? '这一轮只有规则结论，没有送模型判断'
          : '还没有开始分析',
      to: '/agent',
      action: '看研判记录',
    },
    {
      key: 'retrieval',
      name: '全网检索',
      state: (analysis?.missing ?? []).some((item) => item.key === 'registry' || item.key === 'history') ? 'partial' : analysis ? 'used' : 'missing',
      note: analysis
        ? ((analysis.missing ?? []).length
            ? `还缺${analysis.missing.map((item) => item.label).join('、')}，补上能多分析几类`
            : '分析所需的外部信息都已就位')
        : '还没有开始分析',
      to: '/retrieval',
      action: '去检索平台',
    },
    {
      key: 'trace',
      name: '全链路追踪',
      state: analysis ? 'used' : 'missing',
      note: analysis
        ? `从 ${analysis.timeline.length} 个推理步骤到报告，复核记录与改动都可回溯`
        : '分析完成后，推理步骤、证据与复核都会记下来',
      to: `/projects/${props.projectId}/report`,
      action: '看报告',
    },
  ]
})
</script>

<template>
  <section class="panel px-5 py-4">
    <header class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
      <h2 class="text-[15px] font-semibold text-foreground">能力覆盖</h2>
      <p class="text-[12px] text-muted-foreground">五条能力在这个项目里用上了几条；点一条去对应的位置</p>
    </header>

    <!-- 三列到底：这条区块在分析页的左栏里，宽度只有整页的七成；五列会把“规则库与智能体”折行 -->
    <ul class="mt-3 grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
      <li v-for="item in capabilities" :key="item.key">
        <button
          type="button"
          class="flex h-full w-full flex-col rounded-md border border-border px-3.5 py-3 text-left transition-colors duration-150 hover:border-line-strong hover:bg-muted/40"
          @click="router.push(item.to)"
        >
          <span class="flex items-center justify-between gap-2">
            <span class="text-[13px] font-medium text-foreground">{{ item.name }}</span>
            <span class="inline-flex shrink-0 items-center gap-1 text-[12px]" :class="STATE_META[item.state].tone">
              <component :is="STATE_META[item.state].icon" :size="12" :stroke-width="2" aria-hidden="true" />
              {{ STATE_META[item.state].label }}
            </span>
          </span>
          <span class="mt-1.5 flex-1 text-[12px] leading-[1.6] text-muted-foreground">{{ item.note }}</span>
          <span class="mt-2 inline-flex items-center gap-1 text-[12px] text-primary">
            {{ item.action }}
            <ArrowRight :size="12" :stroke-width="1.75" aria-hidden="true" />
          </span>
        </button>
      </li>
    </ul>
  </section>
</template>
