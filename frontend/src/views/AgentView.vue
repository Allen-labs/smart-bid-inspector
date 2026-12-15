<script setup lang="ts">
/**
 * 智能体页：这个智能体做了什么、按什么规则做事、能接什么外部能力。
 *
 * 对话本身不在这一页：全站只有一个对话入口，就是右下角那只眼睛，任何页面一点就开，
 * 在项目里自动带上那个项目的上下文。这一页负责看它的工作记录、边界与配置，
 * 并从顶部的“打开对话”把那只眼睛叫出来。
 */
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useRoute, useRouter } from 'vue-router'

import AgentBoundary from '@/components/agent/AgentBoundary.vue'
import AgentConversations from '@/components/agent/AgentConversations.vue'
import AgentMcp from '@/components/agent/AgentMcp.vue'
import AgentSkills from '@/components/agent/AgentSkills.vue'
import CapabilityLayers from '@/components/agent/CapabilityLayers.vue'
import JudgementRecords from '@/components/agent/JudgementRecords.vue'
import type { OpinionFilter } from '@/components/agent/JudgementStats.vue'
import JudgementStats from '@/components/agent/JudgementStats.vue'
import MiniBars from '@/components/common/MiniBars.vue'
import ModelSettingsPanel from '@/views/models/ModelSettingsPanel.vue'
import { ChevronDown } from '@lucide/vue'
import AgentMark from '@/components/brand/AgentMark.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import Panel from '@/components/common/Panel.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/composables/useAuth'
import AppShell from '@/layouts/AppShell.vue'
import { agentSource } from '@/lib/data'
import { openAssistant } from '@/lib/assistantBridge'

const route = useRoute()
const router = useRouter()
const auth = useAuth()
/** 技能与 MCP 的改动权：有配置权限的人才能改，其他人只读 */
const canConfigure = computed(() => auth.has('external.configure') || auth.has('user.manage'))

const workbenchQuery = useQuery({
  queryKey: ['agent', 'workbench'],
  queryFn: () => agentSource.getWorkbench(),
  retry: false,
})

const agentBars = computed(() => {
  const stat = workbench.value?.stats
  if (!stat || !stat.total) return []
  return [
    { label: '支持', value: stat.supported, tone: 'ok' as const, hint: '模型支持：沿用规则等级' },
    { label: '削弱', value: stat.overruled, tone: 'high' as const, hint: '模型认为另有合理解释：按融合规则处理并留痕' },
    { label: '不足以判断', value: stat.doubtful, tone: 'suspect' as const, hint: '模型存疑：等级保留，补材料' },
    { label: '转人工确认', value: stat.manual, tone: 'muted' as const, hint: '结论与理由不一致时不采用' },
  ]
})

const agentStats = computed<StatBandItem[]>(() => {
  const w = workbench.value
  if (!w) return []
  const stat = w.stats
  return [
    { label: '送交模型', value: stat.total, unit: '条', tone: 'primary' },
    { label: '模型支持', value: stat.supported, unit: '条', tone: 'ok' },
    { label: '模型推翻', value: stat.overruled, unit: '条', tone: 'high' },
    { label: '模型存疑', value: stat.doubtful, unit: '条', tone: 'suspect' },
    { label: '转人工确认', value: stat.manual, unit: '条' },
  ]
})
const workbench = computed(() => workbenchQuery.data.value)
const opinionFilter = ref<OpinionFilter>('all')

/** 分区：工作记录在前，配置在后。地址即事实来源 */
const SECTIONS = [
  { key: 'records', label: '工作记录' },
  { key: 'models', label: '模型服务' },
  { key: 'skills', label: '技能' },
  { key: 'mcp', label: 'MCP 服务' },
  { key: 'conversations', label: '会话记录' },
] as const
type SectionKey = (typeof SECTIONS)[number]['key']

const ALIAS: Record<string, SectionKey> = { chat: 'records' }
const section = computed<SectionKey>(() => {
  const raw = String(route.query.section ?? '')
  return SECTIONS.some((item) => item.key === raw) ? (raw as SectionKey) : (ALIAS[raw] ?? 'records')
})

function goSection(key: SectionKey) {
  const query: Record<string, string> = {}
  for (const [name, value] of Object.entries(route.query)) {
    const first = Array.isArray(value) ? value[0] : value
    if (typeof first === 'string' && first && name !== 'section' && name !== 'project' && name !== 'q') query[name] = first
  }
  if (key !== 'records') query.section = key
  void router.replace({ path: '/agent', query })
}

function openProject(projectId: string) {
  void router.push(`/projects/${projectId}/analysis`)
}

/** 打开全站唯一的对话入口；本项目不在这一页，所以不带项目上下文 */
function talk() {
  openAssistant({})
}
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <PageHeader
        title="智能体"
        description="模型在分析里做了什么、按什么边界做事、接了哪些能力。对话入口在右下角，任何页面一点就开。"
      >
        <template #actions>
          <Button @click="talk">
            <AgentMark :size="18" compact bare class="text-current" />
            打开对话
          </Button>
        </template>
      </PageHeader>

      <StatBand v-if="agentStats.length" :items="agentStats" />

      <!-- 对话入口说明：收成一行，详细信息在展开里；不在本页再摆一个对话框 -->
      <details class="panel group px-5 py-3">
        <summary class="flex cursor-pointer list-none items-center gap-2 text-[13px] text-muted-foreground marker:hidden">
          <AgentMark :size="20" compact bare :thinking="false" />
          <span class="font-medium text-foreground">对话在右下角，所有页面都能用</span>
          <ChevronDown :size="14" :stroke-width="1.75" class="ml-auto shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
        </summary>
        <p class="mt-2 border-t border-border pt-2 text-[13px] leading-6 text-muted-foreground">
          在项目里打开时自动带上这个项目的上下文；在分析页看到某条线索、某个关联组，点“向智能体提问”会把它一并带过去。
          每个项目一段会话，切换项目互不干扰；会话与消息都存在服务端，换页、刷新、重新登录后都能接着聊。
        </p>
      </details>

      <!-- 分区切换 -->
      <div class="inline-flex flex-wrap rounded-sm border border-border bg-muted/40 p-0.5">
        <button
          v-for="item in SECTIONS"
          :key="item.key"
          type="button"
          class="rounded-sm px-3.5 py-1.5 text-[13px] font-medium transition-colors"
          :class="section === item.key ? 'bg-card text-primary shadow-card' : 'text-muted-foreground hover:text-foreground'"
          :aria-pressed="section === item.key"
          @click="goSection(item.key)"
        >
          {{ item.label }}
        </button>
      </div>

      <!-- 工作记录：数字、线索明细、能力三层与边界 -->
      <div v-if="section === 'records'" class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
        <Panel class="min-w-0 xl:col-span-8" title="智能体的工作记录" description="送交模型的线索、模型意见与最终等级" flush>
          <template v-if="workbenchQuery.isPending.value">
            <div class="space-y-3 px-5 py-4">
              <Skeleton class="h-20 w-full" />
              <Skeleton v-for="n in 4" :key="n" class="h-24 w-full" />
            </div>
          </template>
          <ErrorNotice v-else-if="workbenchQuery.isError.value" :error="workbenchQuery.error.value" @retry="workbenchQuery.refetch()" />
          <template v-else-if="workbench">
            <JudgementStats :stats="workbench.stats" :model="opinionFilter" @select="opinionFilter = $event" />
            <JudgementRecords
              :records="workbench.records"
              :filter="opinionFilter"
              @update:filter="opinionFilter = $event"
              @open-project="openProject"
            />
          </template>
        </Panel>

        <div class="flex min-w-0 flex-col gap-4 xl:col-span-4">
          <Panel v-if="agentBars.length" title="模型意见构成" description="送交模型的线索里，模型给了什么态度">
            <MiniBars :rows="agentBars" :max="workbench?.stats.total" />
          </Panel>

          <Panel title="分析能力三层" description="规则与知识库、模型、全网检索的当前状态">
            <div v-if="workbenchQuery.isPending.value" class="space-y-3">
              <Skeleton v-for="n in 3" :key="n" class="h-20 w-full" />
            </div>
            <ErrorNotice v-else-if="workbenchQuery.isError.value" :error="workbenchQuery.error.value" @retry="workbenchQuery.refetch()" />
            <CapabilityLayers v-else-if="workbench" :layers="workbench.layers" />
          </Panel>

          <Panel v-if="workbench" title="智能体的边界" description="只读不写；结论回到原件，由人复核">
            <AgentBoundary :can="workbench.boundary.can" :cannot="workbench.boundary.cannot" />
          </Panel>
        </div>
      </div>

      <!-- 模型服务：智能体的底座 -->
      <ModelSettingsPanel v-else-if="section === 'models'" />

      <Panel v-else-if="section === 'skills'" title="技能" description="回答方式：每条是一段可开关的提示词扩展，保存后下一次提问生效">
        <AgentSkills :can-configure="canConfigure" />
      </Panel>

      <Panel v-else-if="section === 'mcp'" title="MCP 服务" description="外部工具接入：按 MCP 规范的 HTTP 传输对接，可配置地址与鉴权头">
        <AgentMcp :can-configure="canConfigure" />
      </Panel>

      <Panel v-else title="会话记录" description="问答落库保存：切换页面、重新登录后仍可回看，工具调用记录一并保留">
        <AgentConversations />
      </Panel>
    </div>
  </AppShell>
</template>
