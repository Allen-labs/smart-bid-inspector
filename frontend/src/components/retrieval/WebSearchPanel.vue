<script setup lang="ts">
/**
 * 全网检索：检索能力的真实状态（联网网关模式、各检索源可用与原因）+「按投标人检索」动作。
 * 状态来自 GET /api/web-search/status；检索来自 POST /api/projects/{id}/web-lookup。
 * 检索能力不可用时如实显示原因与接入办法，不假装检索成功。
 */
import { Globe, LoaderCircle } from '@lucide/vue'
import { computed, ref } from 'vue'

import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import WebLookupRunner from '@/components/retrieval/WebLookupRunner.vue'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { useProjects } from '@/composables/useData'
import { useWebSearchStatus } from '@/composables/useWebSearch'

const statusQuery = useWebSearchStatus()
const projectsQuery = useProjects()

const projects = computed(() => (projectsQuery.data.value ?? []).map((item) => ({ id: item.id, name: item.name })))

/** 一个检索源现在的样子：能用，或者写明为什么不能用 */
interface WebSourceState {
  kind: string
  name: string
  enabled: boolean
  reason: string
}

/** 界面里把各检索源叫 sources；接口里的字段名是 backends */
const webStatus = computed(() => {
  const raw = statusQuery.data.value
  if (!raw) return null
  return {
    gateway: raw.gateway ?? null,
    sources: raw.backends ?? [],
    available: raw.available === true,
  }
})

/** 每个检索源怎么接入：按 kind 给一句可执行的指引 */
function howToEnable(source: WebSourceState): string {
  if (source.kind === 'searxng') return '接入方式：在部署配置中填写自建检索服务（SearXNG）的地址。该服务部署在内网，无需凭据。'
  if (source.kind === 'bocha') return '接入方式：在下方检索源中启用「博查网页检索」，并为其配置接口凭据。'
  return '接入方式：由维护人员在配置中启用该检索源。'
}

/* ---------------------------------- 按投标人检索 ---------------------------------- */

const projectId = ref('')
/** 执行器按项目重新创建（:key），这里只拿它的 run() 与运行状态 */
const runner = ref<{ run: () => void; running: boolean } | null>(null)

function startLookup() {
  runner.value?.run()
}
</script>

<template>
  <Panel
    title="全网检索"
    description="检索公开网页，按投标人逐家查；命中的网页只是线索，不参与关系推理，也不直接进结论"
    flush
  >
    <!-- 加载骨架 -->
    <div v-if="statusQuery.isPending.value" class="space-y-3 px-5 py-4">
      <Skeleton class="h-5 w-64" />
      <Skeleton class="h-10 w-full" />
    </div>

    <ErrorNotice v-else-if="statusQuery.isError.value" :error="statusQuery.error.value" @retry="statusQuery.refetch()" />

    <div v-else-if="webStatus" class="px-5 py-4">
      <!-- 能力状态：网关模式 + 各检索源 -->
      <div class="flex flex-wrap items-center gap-x-6 gap-y-2">
        <span class="inline-flex items-center gap-1.5 text-[13px] text-muted-foreground">
          <Globe class="size-4" :stroke-width="1.75" aria-hidden="true" />
          联网网关：<strong class="font-medium" :class="webStatus.gateway?.allowed ? 'text-grade-ok' : 'text-foreground'">
            {{ webStatus.gateway?.label ?? '未知' }}
          </strong>
        </span>
        <span
          v-for="source in webStatus.sources"
          :key="source.kind"
          class="inline-flex items-center gap-1.5 text-[13px]"
          :title="source.enabled ? '' : source.reason"
        >
          <span
            class="size-1.5 rounded-full"
            :class="source.enabled ? 'bg-grade-ok-solid' : 'bg-grade-pending-solid'"
            aria-hidden="true"
          />
          <span class="text-foreground">{{ source.name }}</span>
          <span class="text-xs" :class="source.enabled ? 'text-grade-ok' : 'text-muted-foreground'">
            {{ source.enabled ? '可用' : '不可用' }}
          </span>
        </span>
      </div>

      <!-- 不可用：原因 + 怎么接入 -->
      <div v-if="!webStatus.available" class="mt-3 rounded-md border border-border bg-muted/40 px-4 py-3">
        <p class="text-[13px] font-medium text-foreground">当前无法检索公开网页</p>
        <ul class="mt-1.5 space-y-1">
          <li v-for="source in webStatus.sources" :key="source.kind" class="text-xs leading-[1.7] text-muted-foreground">
            {{ source.name }}：{{ source.reason || '未启用' }}。{{ howToEnable(source) }}
          </li>
          <li v-if="webStatus.gateway && !webStatus.gateway.allowed" class="text-xs leading-[1.7] text-muted-foreground">
            联网网关当前为「{{ webStatus.gateway.label }}」：所有检索均不出网。如需放开，由具备检索源配置权限的人员操作联网开关；本机尚未配置检索源时，接入方式见上方各检索源说明。
          </li>
        </ul>
      </div>

      <!-- 按投标人检索：选项目 → 执行 → 逐家展示 -->
      <div class="mt-4 border-t border-border pt-4">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-[13px] font-medium text-foreground">按投标人检索</span>
          <Select v-model="projectId">
            <SelectTrigger class="h-8 w-72 max-w-full text-[13px]" aria-label="选择要检索的项目">
              <SelectValue placeholder="选择项目" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="project in projects" :key="project.id" :value="project.id">
                {{ project.name }}
              </SelectItem>
            </SelectContent>
          </Select>
          <button
            v-if="projectId"
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-sm bg-primary px-3 text-[13px] font-medium text-primary-foreground transition-colors hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="!runner || runner.running"
            @click="startLookup"
          >
            <LoaderCircle v-if="runner?.running" class="size-3.5 animate-spin" :stroke-width="1.75" aria-hidden="true" />
            {{ runner?.running ? '正在检索…' : '按投标人检索' }}
          </button>
        </div>

        <div v-if="projectId" class="mt-3">
          <WebLookupRunner :key="projectId" ref="runner" :project-id="projectId" />
        </div>
      </div>
    </div>
  </Panel>
</template>
