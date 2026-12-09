<script setup lang="ts">
/**
 * 智能体页：回答模型与规则怎么配合，智能体能做什么。
 * 顶部研判统计 -> 研判记录（规则等级、模型意见、最终等级三列并排）-> 分析能力三层
 * -> 模型配置 -> 智能体的边界 -> 外部智能体接入。没有配置权限的人只读。
 */
import { KeyRound } from '@lucide/vue'
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AgentBoundary from '@/components/agent/AgentBoundary.vue'
import AgentCapabilities from '@/components/agent/AgentCapabilities.vue'
import AgentConversations from '@/components/agent/AgentConversations.vue'
import AgentMcp from '@/components/agent/AgentMcp.vue'
import AgentSkills from '@/components/agent/AgentSkills.vue'
import CapabilityLayers from '@/components/agent/CapabilityLayers.vue'
import ExternalAgents from '@/components/agent/ExternalAgents.vue'
import JudgementRecords from '@/components/agent/JudgementRecords.vue'
import JudgementStats from '@/components/agent/JudgementStats.vue'
import type { OpinionFilter } from '@/components/agent/JudgementStats.vue'
import ModelConfig from '@/components/agent/ModelConfig.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/composables/useAuth'
import AppShell from '@/layouts/AppShell.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import { agentSource } from '@/lib/data'

const route = useRoute()
const router = useRouter()
const auth = useAuth()
const canConfigure = computed(() => auth.has('external.configure') || auth.has('user.manage'))

const workbenchQuery = useQuery({
  queryKey: ['agent', 'workbench'],
  queryFn: () => agentSource.getWorkbench(),
  retry: false,
})

const workbench = computed(() => workbenchQuery.data.value)

const opinionFilter = ref<OpinionFilter>('all')

/** 四个分区：能力与策略、技能、MCP、会话；地址即事实来源 */
const SECTIONS = [
  { key: 'capability', label: '能力与策略' },
  { key: 'skills', label: '技能' },
  { key: 'mcp', label: 'MCP 服务' },
  { key: 'conversations', label: '会话记录' },
] as const
type SectionKey = (typeof SECTIONS)[number]['key']

const section = computed<SectionKey>(() => {
  const raw = String(route.query.section ?? '')
  return SECTIONS.some((item) => item.key === raw) ? (raw as SectionKey) : 'capability'
})
function goSection(key: SectionKey) {
  void router.replace({ path: '/agent', query: { section: key } })
}

function openProject(projectId: string) {
  void router.push(`/projects/${projectId}/analysis`)
}
</script>

<template>
  <AppShell>
    <!-- 加载骨架 -->
    <template v-if="workbenchQuery.isPending.value">
      <div class="panel px-5 py-4">
        <Skeleton class="h-5 w-64" />
        <div class="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Skeleton v-for="n in 4" :key="n" class="h-24 w-full" />
        </div>
      </div>
      <div class="panel mt-5 p-5">
        <Skeleton class="h-5 w-40" />
        <Skeleton v-for="n in 6" :key="n" class="mt-3 h-11 w-full" />
      </div>
      <div class="panel mt-5 p-5">
        <Skeleton class="h-5 w-56" />
        <div class="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
          <Skeleton v-for="n in 3" :key="n" class="h-32 w-full" />
        </div>
      </div>
    </template>

    <!-- 出错重试 -->
    <ErrorNotice v-else-if="workbenchQuery.isError.value" :error="workbenchQuery.error.value" @retry="workbenchQuery.refetch()" />

    <!-- 正常内容 -->
    <template v-else-if="workbench">
      <div class="space-y-5">
        <PageHeader title="智能体" description="模型与规则怎么配合：逐条判断、给出理由，与规则等级并排展示" />

        <!-- 分区切换 -->
        <div class="inline-flex flex-wrap rounded-sm border border-border bg-muted/40 p-0.5">
          <button
            v-for="item in SECTIONS"
            :key="item.key"
            type="button"
            class="rounded-sm px-3.5 py-1.5 text-[13px] font-medium transition-colors"
            :class="section === item.key ? 'bg-card text-primary shadow-card' : 'text-muted-foreground hover:text-foreground'"
            @click="goSection(item.key)"
          >
            {{ item.label }}
          </button>
        </div>

        <!-- 能力与策略 -->
        <template v-if="section === 'capability'">
          <AgentCapabilities :workbench="workbench" :can-configure="canConfigure" />
        </template>

        <!-- 技能：可开关、可改提示词 -->
        <Panel v-else-if="section === 'skills'" title="技能" description="助手怎么答：每条是一段可开关的提示词扩展，改了即时生效">
          <AgentSkills :can-configure="canConfigure" />
        </Panel>

        <!-- MCP 服务：真连、真列工具 -->
        <Panel v-else-if="section === 'mcp'" title="MCP 服务" description="外部工具接入：按 MCP 规范的 HTTP 传输对接，能配地址与鉴权头">
          <AgentMcp :can-configure="canConfigure" />
        </Panel>

        <!-- 会话记录 -->
        <Panel v-else title="会话记录" description="问答落库：换页面、重进系统都还在，工具痕迹一起保留">
          <AgentConversations />
        </Panel>

        <!-- 1. 研判统计：属于能力与策略分区 -->
        <template v-if="section === 'capability'">
        <!-- 1. 研判统计 -->
        <Panel
          title="研判统计"
          description="模型对每条线索给出意见，与规则等级并排显示，最终等级由两者融合而来。点一个数，下面的记录只看这一类。"
          flush
        >
          <JudgementStats :stats="workbench.stats" :model="opinionFilter" @select="opinionFilter = $event" />
        </Panel>

        <!-- 2. 研判记录 -->
        <Panel title="研判记录" :description="`共 ${workbench.records.length} 条，点一行展开模型给的理由`" flush>
          <JudgementRecords :records="workbench.records" :filter="opinionFilter" @update:filter="opinionFilter = $event" @open-project="openProject" />
        </Panel>

        <!-- 3. 分析能力三层 -->
        <Panel title="分析能力三层" description="离线规则与知识库、模型、检索平台各自现在的状态，以及这个状态意味着什么。">
          <CapabilityLayers :layers="workbench.layers" />
        </Panel>

        <!-- 4. 模型配置 -->
        <Panel title="模型配置" description="按分析任务配置模型；改了名称要点“检查连通”，通不通当场知道。" flush>
          <template #actions>
            <span v-if="!canConfigure" class="inline-flex items-center gap-1 text-xs text-muted-foreground">
              <KeyRound class="size-3.5" :stroke-width="1.75" />
              没有配置权限，只能看
            </span>
          </template>
          <ModelConfig :models="workbench.models" :can-configure="canConfigure" />
        </Panel>

        </template>

        <!-- 5 + 6. 边界与外部智能体：属于能力与策略分区 -->
        <div v-if="section === 'capability'" class="grid grid-cols-1 gap-5 2xl:grid-cols-12">
          <Panel title="智能体的边界" class="min-w-0 2xl:col-span-7">
            <AgentBoundary :can="workbench.boundary.can" :cannot="workbench.boundary.cannot" />
          </Panel>
          <Panel title="外部智能体接入" class="min-w-0 2xl:col-span-5">
            <ExternalAgents :agents="workbench.external_agents" :can-configure="canConfigure" />
          </Panel>
        </div>
      </div>
    </template>
  </AppShell>
</template>
