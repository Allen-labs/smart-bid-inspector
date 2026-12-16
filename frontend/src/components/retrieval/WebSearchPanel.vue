<script setup lang="ts">
/**
 * 全网检索：检索能力的真实状态（联网网关模式、各检索源可用与原因）。
 * 状态来自 GET /api/web-search/status；具体项目补证在项目分析中执行，这里只维护检索平台本身。
 */
import { Globe } from '@lucide/vue'
import { computed } from 'vue'

import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { useWebSearchStatus } from '@/composables/useWebSearch'

const statusQuery = useWebSearchStatus()

interface WebSourceState {
  kind: string
  name: string
  enabled: boolean
  reason: string
}

const webStatus = computed(() => {
  const raw = statusQuery.data.value
  if (!raw) return null
  return {
    gateway: raw.gateway ?? null,
    sources: raw.backends ?? [],
    available: raw.available === true,
  }
})

function howToEnable(source: WebSourceState): string {
  if (source.kind === 'searxng') return '接入方式：在部署配置中填写自建检索服务（SearXNG）的地址。该服务部署在内网，无需凭据。'
  if (source.kind === 'bocha') return '接入方式：在下方检索源中启用「博查网页检索」，并为其配置接口凭据。'
  return '接入方式：由维护人员在配置中启用该检索源。'
}
</script>

<template>
  <Panel title="全网检索" description="公开网页信息检索能力的接入状态；项目内的联网补证在项目分析中执行" flush>
    <div v-if="statusQuery.isPending.value" class="space-y-3 px-5 py-4">
      <Skeleton class="h-5 w-64" />
      <Skeleton class="h-10 w-full" />
    </div>

    <ErrorNotice v-else-if="statusQuery.isError.value" :error="statusQuery.error.value" @retry="statusQuery.refetch()" />

    <div v-else-if="webStatus" class="px-5 py-4">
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
          <span class="size-1.5 rounded-full" :class="source.enabled ? 'bg-grade-ok-solid' : 'bg-grade-pending-solid'" aria-hidden="true" />
          <span class="text-foreground">{{ source.name }}</span>
          <span class="text-xs" :class="source.enabled ? 'text-grade-ok' : 'text-muted-foreground'">
            {{ source.enabled ? '可用' : '未接入' }}
          </span>
        </span>
      </div>

      <div v-if="!webStatus.available" class="mt-3 rounded-md border border-border bg-muted/40 px-4 py-3">
        <p class="text-[13px] font-medium text-foreground">公开信息检索尚未接入</p>
        <ul class="mt-1.5 space-y-1">
          <li v-for="source in webStatus.sources" :key="source.kind" class="text-xs leading-[1.7] text-muted-foreground">
            {{ source.name }}：{{ source.reason || '未启用' }}。{{ howToEnable(source) }}
          </li>
          <li v-if="webStatus.gateway && !webStatus.gateway.allowed" class="text-xs leading-[1.7] text-muted-foreground">
            联网网关当前为「{{ webStatus.gateway.label }}」：检索请求不出网。配置检索源并开启联网后，项目分析会自动补充公开信息。
          </li>
        </ul>
      </div>
    </div>
  </Panel>
</template>