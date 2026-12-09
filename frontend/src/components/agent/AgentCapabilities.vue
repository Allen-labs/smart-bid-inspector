<script setup lang="ts">
/**
 * 智能体的能力清单、工具与技能、MCP 接入、分析策略。
 * 每一项都标明现在的真实状态：能用 / 未接入。未接入的开关置灰并写明“本期未接入”，
 * 不做成能点的假按钮；策略项标注“改了暂时不影响分析”，等后端接上再通电。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Bot, Check, CircleAlert, Plug, Puzzle, Wrench } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Switch } from '@/components/ui/switch'
import { analysisPolicyApi, type AnalysisPolicy } from '@/lib/api/assistant'
import { errorText } from '@/lib/api'
import type { AgentWorkbench } from '@/lib/types/agent'

const props = defineProps<{ workbench: AgentWorkbench; canConfigure: boolean }>()

/**
 * 工具：助手在回答时真能调用的只读工具，与后端 app/assistant_tools.py 一致。
 * 四个都是读：读项目线索、读材料清单、检索知识库、按编号读规则。
 * 写操作（触发分析、代填复核意见）不做——助手不改业务数据、不改结论。
 */
const TOOLS = [
  { key: 'read-project', name: '读项目线索', detail: '读当前项目的线索：标题、等级、类别、规则编号与一条原文摘录', enabled: true, available: true },
  { key: 'read-materials', name: '读材料清单', detail: '读当前项目有哪些文件、属于哪类、解析了没有、归属哪家投标人', enabled: true, available: true },
  { key: 'search-knowledge', name: '检索知识库', detail: '按关键词查已发布的法规、规则、手法、案例与术语', enabled: true, available: true },
  { key: 'get-rule', name: '按编号读规则', detail: '读一条规则的等级、依据、判定信号与排除情形', enabled: true, available: true },
] as const

/**
 * 技能：成套的分析动作。随问随答已经能用（带上面四个只读工具）；
 * 其余三项规划中——它们的产出要落到报告或复核意见里，属于写操作，尚未开放。
 */
const SKILLS = [
  { key: 'qa', name: '随问随答', detail: '按“结论、事实、推断、建议”四段作答，可自行查线索、材料、知识库与规则', available: true },
  { key: 'clue-walkthrough', name: '逐条线索讲证据', detail: '把一条线索的原文、规则判定与下一步核实串起来讲', available: false },
  { key: 'group-briefing', name: '关联组口头汇报', detail: '按关联组生成一段可念的汇报稿', available: false },
  { key: 'gap-advice', name: '缺件补证建议', detail: '按未分析类别列出要补哪些材料、补了能多分析什么', available: false },
] as const

/** MCP 服务：外部工具接入。一个都没有接。 */
const MCPS = [
  { key: 'mcp-court', name: '裁判文书检索服务', detail: '通过 MCP 查裁判文书摘要；要等服务端地址与凭据，以及出网白名单', available: false },
  { key: 'mcp-credit', name: '企业征信服务', detail: '通过 MCP 查企业征信摘要；要服务商开通并配好凭据', available: false },
] as const

/* ---------------- 分析策略：存在后端，下一次分析即按它执行 ---------------- */

const queryClient = useQueryClient()

const policyQuery = useQuery({
  queryKey: ['analysis', 'policy'],
  queryFn: () => analysisPolicyApi.get(),
  retry: false,
})

/** 表单初值取后端的当前值；后端没响应时用与后端一致的默认值 */
const strategy = ref({
  lowConfidenceOnly: true,
  statutoryAlways: true,
  maxPerRun: 12,
  temperature: 0.1,
})

watch(
  () => policyQuery.data.value,
  (policy) => {
    if (!policy) return
    strategy.value = {
      lowConfidenceOnly: policy.low_confidence_only,
      statutoryAlways: policy.statutory_always,
      maxPerRun: policy.max_per_run,
      temperature: policy.temperature,
    }
  },
  { immediate: true },
)

const dirty = computed(() => {
  const policy = policyQuery.data.value
  if (!policy) return true
  return (
    policy.low_confidence_only !== strategy.value.lowConfidenceOnly ||
    policy.statutory_always !== strategy.value.statutoryAlways ||
    policy.max_per_run !== strategy.value.maxPerRun ||
    Math.abs(policy.temperature - strategy.value.temperature) > 0.0001
  )
})

const saveMutation = useMutation({
  mutationFn: (body: AnalysisPolicy) => analysisPolicyApi.save(body),
  onSuccess: (saved) => {
    queryClient.setQueryData(['analysis', 'policy'], saved)
    toast.success('策略已保存', { description: '下一次分析就按新策略执行；已经出过的结论不变。' })
  },
  onError: (error) => toast.error('策略没有保存成功', { description: errorText(error) }),
})

function saveStrategy() {
  saveMutation.mutate({
    low_confidence_only: strategy.value.lowConfidenceOnly,
    statutory_always: strategy.value.statutoryAlways,
    max_per_run: strategy.value.maxPerRun,
    temperature: Number(strategy.value.temperature.toFixed(1)),
  })
}

const updatedAt = computed(() => {
  const policy = policyQuery.data.value
  if (!policy?.updated_by) return ''
  return `${policy.updated_by} 于 ${policy.updated_at ? new Date(policy.updated_at).toLocaleString('zh-CN', { hour12: false }) : '—'} 修改`
})

const connectedMcp = computed(() => props.workbench.external_agents.filter((item) => item.connected).length)

function notConnected() {
  toast('本期未接入：这一项要后端支持，界面先留好位置')
}
</script>

<template>
  <div class="space-y-5">
    <!-- 能力清单 -->
    <section class="panel p-5">
      <header class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 class="text-[15px] font-semibold text-foreground">能做什么</h2>
        <p class="text-[12px] text-muted-foreground">现在能用 {{ SKILLS.filter((s) => s.available).length }} 项技能、{{ TOOLS.filter((t) => t.available).length }} 个工具；标注“未接入”的要等后端支持</p>
      </header>

      <div class="mt-4 grid gap-4 lg:grid-cols-3">
        <!-- 工具 -->
        <div>
          <h3 class="flex items-center gap-1.5 text-[13px] font-medium text-foreground">
            <Wrench :size="14" :stroke-width="1.75" aria-hidden="true" />
            工具
          </h3>
          <ul class="mt-2 space-y-2">
            <li v-for="tool in TOOLS" :key="tool.key" class="rounded-md border border-border px-3 py-2.5">
              <div class="flex items-center justify-between gap-2">
                <p class="truncate text-[13px] font-medium text-foreground">{{ tool.name }}</p>
                <span
                  v-if="tool.available"
                  class="inline-flex shrink-0 items-center gap-1 text-[12px] text-grade-ok"
                >
                  <Check :size="12" :stroke-width="2" aria-hidden="true" />
                  可用
                </span>
                <span v-else class="shrink-0 rounded-full bg-muted px-1.5 py-0.5 text-[12px] text-muted-foreground">未接入</span>
              </div>
              <p class="mt-1 text-[12px] leading-[1.6] text-muted-foreground">{{ tool.detail }}</p>
            </li>
          </ul>
        </div>

        <!-- 技能 -->
        <div>
          <h3 class="flex items-center gap-1.5 text-[13px] font-medium text-foreground">
            <Puzzle :size="14" :stroke-width="1.75" aria-hidden="true" />
            技能
          </h3>
          <ul class="mt-2 space-y-2">
            <li v-for="skill in SKILLS" :key="skill.key" class="rounded-md border border-border px-3 py-2.5">
              <div class="flex items-center justify-between gap-2">
                <p class="truncate text-[13px] font-medium text-foreground">{{ skill.name }}</p>
                <span v-if="skill.available" class="inline-flex shrink-0 items-center gap-1 text-[12px] text-grade-ok">
                  <Check :size="12" :stroke-width="2" aria-hidden="true" />
                  可用
                </span>
                <span v-else class="shrink-0 rounded-full bg-muted px-1.5 py-0.5 text-[12px] text-muted-foreground">未接入</span>
              </div>
              <p class="mt-1 text-[12px] leading-[1.6] text-muted-foreground">{{ skill.detail }}</p>
            </li>
          </ul>
        </div>

        <!-- MCP -->
        <div>
          <h3 class="flex items-center gap-1.5 text-[13px] font-medium text-foreground">
            <Plug :size="14" :stroke-width="1.75" aria-hidden="true" />
            MCP 服务
          </h3>
          <ul class="mt-2 space-y-2">
            <li v-for="mcp in MCPS" :key="mcp.key" class="rounded-md border border-dashed border-border px-3 py-2.5">
              <div class="flex items-center justify-between gap-2">
                <p class="truncate text-[13px] font-medium text-foreground">{{ mcp.name }}</p>
                <span class="shrink-0 rounded-full bg-muted px-1.5 py-0.5 text-[12px] text-muted-foreground">未接入</span>
              </div>
              <p class="mt-1 text-[12px] leading-[1.6] text-muted-foreground">{{ mcp.detail }}</p>
              <button
                type="button"
                class="mt-1.5 text-[12px] text-muted-foreground underline decoration-dotted underline-offset-4 hover:text-foreground"
                @click="notConnected"
              >
                配置服务地址
              </button>
            </li>
          </ul>
          <p class="mt-2 flex items-start gap-1.5 text-[12px] leading-[1.6] text-muted-foreground">
            <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
            已接入 {{ connectedMcp }} 个外部智能体；MCP 服务一个都没接，接入要后端支持。
          </p>
        </div>
      </div>
    </section>

    <!-- 分析策略 -->
    <section class="panel p-5">
      <header class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 class="text-[15px] font-semibold text-foreground">分析策略</h2>
        <p class="text-[12px] text-muted-foreground">哪些线索交给模型判断、一次最多判断几条</p>
      </header>

      <div class="mt-4 grid gap-4 lg:grid-cols-2">
        <div class="space-y-3">
          <label class="flex items-start justify-between gap-3 rounded-md border border-border px-3.5 py-3">
            <span class="min-w-0">
              <span class="block text-[13px] font-medium text-foreground">只把不确定的线索交给模型</span>
              <span class="mt-0.5 block text-[12px] leading-[1.6] text-muted-foreground">
                规则已经能定、证据充分的线索不重复送模型，省时间也省调用
              </span>
            </span>
            <Switch v-model="strategy.lowConfidenceOnly" class="mt-0.5 shrink-0" :disabled="!canConfigure" aria-label="只把不确定的线索交给模型" />
          </label>

          <label class="flex items-start justify-between gap-3 rounded-md border border-border px-3.5 py-3">
            <span class="min-w-0">
              <span class="block text-[13px] font-medium text-foreground">法定情形一律复核</span>
              <span class="mt-0.5 block text-[12px] leading-[1.6] text-muted-foreground">
                命中“视为串通”的强规则，无论多确定都让模型再判一次，防止误报
              </span>
            </span>
            <Switch v-model="strategy.statutoryAlways" class="mt-0.5 shrink-0" :disabled="!canConfigure" aria-label="法定情形一律复核" />
          </label>
        </div>

        <div class="space-y-3">
          <div class="rounded-md border border-border px-3.5 py-3">
            <div class="flex items-baseline justify-between gap-3">
              <p class="text-[13px] font-medium text-foreground">一次分析最多判断</p>
              <p class="num text-[13px] text-muted-foreground">{{ strategy.maxPerRun }} 条线索</p>
            </div>
            <input
              v-model.number="strategy.maxPerRun"
              type="range"
              min="4"
              max="40"
              step="2"
              :disabled="!canConfigure"
              class="mt-3 w-full accent-[var(--primary)]"
              aria-label="一次分析最多判断几条线索"
            />
            <p class="mt-1.5 text-[12px] leading-[1.6] text-muted-foreground">超出部分只给规则结论，不送模型；调大更全面，但分析更慢</p>
          </div>

          <div class="rounded-md border border-border px-3.5 py-3">
            <div class="flex items-baseline justify-between gap-3">
              <p class="text-[13px] font-medium text-foreground">判断的稳定程度</p>
              <p class="num text-[13px] text-muted-foreground">{{ strategy.temperature.toFixed(1) }}</p>
            </div>
            <input
              v-model.number="strategy.temperature"
              type="range"
              min="0"
              max="2"
              step="0.1"
              :disabled="!canConfigure"
              class="mt-3 w-full accent-[var(--primary)]"
              aria-label="模型判断的稳定程度"
            />
            <p class="mt-1.5 text-[12px] leading-[1.6] text-muted-foreground">越低越稳定、结论越一致；越高越发散。默认 0.1，通常不需要调。</p>
          </div>
        </div>
      </div>

      <footer class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3.5">
        <p class="flex items-start gap-1.5 text-[12px] leading-[1.6] text-muted-foreground">
          <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          保存后从下一次分析起生效；已经出过的结论不变。{{ updatedAt ? `最近一次修改：${updatedAt}。` : '' }}
        </p>
        <div class="flex items-center gap-2">
          <span v-if="!canConfigure" class="text-[12px] text-muted-foreground">没有配置权限，只能看</span>
          <span v-else-if="policyQuery.isError.value" class="text-[12px] text-grade-high">读不到当前策略，保存前请确认后端在运行</span>
          <button
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-sm bg-primary px-3 text-[13px] font-medium text-primary-foreground disabled:opacity-50"
            :disabled="!canConfigure || !dirty || saveMutation.isPending.value"
            @click="saveStrategy"
          >
            <Bot :size="14" :stroke-width="1.75" aria-hidden="true" />
            {{ saveMutation.isPending.value ? '正在保存…' : dirty ? '保存策略' : '已保存' }}
          </button>
        </div>
      </footer>
    </section>
  </div>
</template>
