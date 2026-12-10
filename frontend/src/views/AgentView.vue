<script setup lang="ts">
/**
 * 智能体页：第一眼是与智能体的真实对话（流式回答、带工具调用轨迹、可停止），
 * 其次是它的真实工作记录（送过模型的线索：模型意见、最终等级、理由），配置放在后面的分区。
 * 右栏全部来自 /api/assistant/judgements；模型配置由「模型服务」分区直连 /api/models。
 */
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useRoute, useRouter } from 'vue-router'

import AgentBoundary from '@/components/agent/AgentBoundary.vue'
import AgentChatPanel from '@/components/agent/AgentChatPanel.vue'
import AgentConversations from '@/components/agent/AgentConversations.vue'
import AgentMcp from '@/components/agent/AgentMcp.vue'
import AgentSkills from '@/components/agent/AgentSkills.vue'
import CapabilityLayers from '@/components/agent/CapabilityLayers.vue'
import JudgementRecords from '@/components/agent/JudgementRecords.vue'
import type { OpinionFilter } from '@/components/agent/JudgementStats.vue'
import JudgementStats from '@/components/agent/JudgementStats.vue'
import ModelSettingsPanel from '@/views/models/ModelSettingsPanel.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/composables/useAuth'
import AppShell from '@/layouts/AppShell.vue'
import { agentSource } from '@/lib/data'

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

const workbench = computed(() => workbenchQuery.data.value)

const opinionFilter = ref<OpinionFilter>('all')

/** 首屏是对话与记录；配置分区放在后面。地址即事实来源，切分区时保留项目上下文 */
const SECTIONS = [
  { key: 'chat', label: '对话与记录' },
  { key: 'models', label: '模型服务' },
  { key: 'skills', label: '技能' },
  { key: 'mcp', label: 'MCP 服务' },
  { key: 'conversations', label: '会话记录' },
] as const
type SectionKey = (typeof SECTIONS)[number]['key']

const section = computed<SectionKey>(() => {
  const raw = String(route.query.section ?? '')
  return SECTIONS.some((item) => item.key === raw) ? (raw as SectionKey) : 'chat'
})

function goSection(key: SectionKey) {
  const query: Record<string, string> = {}
  for (const [name, value] of Object.entries(route.query)) {
    const first = Array.isArray(value) ? value[0] : value
    if (typeof first === 'string' && first && name !== 'section') query[name] = first
  }
  if (key !== 'chat') query.section = key
  void router.replace({ path: '/agent', query })
}

function openProject(projectId: string) {
  void router.push(`/projects/${projectId}/analysis`)
}
</script>

<template>
  <AppShell>
    <div class="space-y-5">
      <PageHeader
        title="智能体"
        description="围绕项目的问答与分析：线索从哪里来、涉及哪些投标人、下一步核实什么。只读取分析结果，不改动任何数据，问答与工具调用全程留痕。"
      />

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

      <!-- 首屏：左对话（示波屏），右工作记录。对话卡钉在左侧，记录往下滚时不用抬头找 -->
      <div v-if="section === 'chat'" class="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <div class="min-w-0 self-start xl:col-span-8 xl:sticky xl:top-4">
          <AgentChatPanel />
        </div>

        <div class="min-w-0 space-y-5 xl:col-span-4">
          <!-- 工作记录：数字与列表都来自真实接口 -->
          <Panel
            title="智能体的工作记录"
            description="送交模型的线索与等级判定"
            flush
          >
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

          <!-- 能力三层：离线规则与知识库、模型、全网检索的真实状态 -->
          <Panel title="分析能力三层" description="规则与知识库、模型、全网检索的当前状态及影响">
            <div v-if="workbenchQuery.isPending.value" class="space-y-3">
              <Skeleton v-for="n in 3" :key="n" class="h-20 w-full" />
            </div>
            <ErrorNotice v-else-if="workbenchQuery.isError.value" :error="workbenchQuery.error.value" @retry="workbenchQuery.refetch()" />
            <CapabilityLayers v-else-if="workbench" :layers="workbench.layers" />
          </Panel>

          <!-- 边界：能查什么、不能改什么 -->
          <Panel v-if="workbench" title="智能体的边界" description="只读不写；结论回到原件，由人复核">
            <AgentBoundary :can="workbench.boundary.can" :cannot="workbench.boundary.cannot" />
          </Panel>
        </div>
      </div>

      <!-- 模型服务：智能体的底座。按配置组管理提供方与模型，可切换、可查一次连通 -->
      <ModelSettingsPanel v-else-if="section === 'models'" />

      <!-- 技能：可开关、可改提示词 -->
      <Panel v-else-if="section === 'skills'" title="技能" description="回答方式：每条是一段可开关的提示词扩展，保存后下一次提问生效">
        <AgentSkills :can-configure="canConfigure" />
      </Panel>

      <!-- MCP 服务：真连、真列工具 -->
      <Panel v-else-if="section === 'mcp'" title="MCP 服务" description="外部工具接入：按 MCP 规范的 HTTP 传输对接，可配置地址与鉴权头">
        <AgentMcp :can-configure="canConfigure" />
      </Panel>

      <!-- 会话记录 -->
      <Panel v-else title="会话记录" description="问答落库保存：切换页面、重新登录后仍可回看，工具调用记录一并保留">
        <AgentConversations />
      </Panel>
    </div>
  </AppShell>
</template>
