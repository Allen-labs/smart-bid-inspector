<script setup lang="ts">
/**
 * 按投标人检索的执行器：对选定的项目调 POST /api/projects/{id}/web-lookup，
 * 逐家展示命中的公开网页（标题、摘要、来源站点、原文链接）。
 * 组件按项目编号重新创建（父级用 :key），这样 useWebLookup(projectId) 闭包里永远持有当前项目。
 */
import { ExternalLink, LoaderCircle, RotateCcw } from '@lucide/vue'
import { computed, ref } from 'vue'

import ErrorNotice from '@/components/common/ErrorNotice.vue'
import { Button } from '@/components/ui/button'
import { isWebSearchUnavailable, useWebLookup } from '@/composables/useWebSearch'
import { errorText } from '@/lib/api'
import type { WebLookupReply } from '@/lib/types/websearch'

const props = defineProps<{ projectId: string }>()

const lookup = useWebLookup(props.projectId)

const reply = ref<WebLookupReply | null>(null)
const unavailable = ref(false)
const failText = ref('')

const running = computed(() => lookup.isPending.value)

defineExpose({ run, running })

function run() {
  if (running.value) return
  reply.value = null
  failText.value = ''
  unavailable.value = false
  lookup.mutate(undefined, {
    onSuccess: (data) => {
      reply.value = data
    },
    onError: (error) => {
      if (isWebSearchUnavailable(error)) unavailable.value = true
      else failText.value = errorText(error)
    },
  })
}
</script>

<template>
  <div class="space-y-3">
    <!-- 还没检索过 -->
    <p v-if="!reply && !unavailable && !failText && !running" class="text-xs leading-[1.65] text-muted-foreground">
      点击「按投标人检索」后，逐家检索公开网页中的中标公告与股东、实际控制人信息，结果列在下方。
      检索命中的网页摘要只作线索，不参与关系推理，也不直接进入结论；引用时附原文链接。
    </p>

    <!-- 进行中 -->
    <p v-else-if="running" class="flex items-center gap-2 text-[13px] text-muted-foreground">
      <LoaderCircle class="size-4 animate-spin" :stroke-width="1.75" aria-hidden="true" />
      正在逐家检索投标人，投标人较多时耗时较长…
    </p>

    <!-- 检索能力不可用：说清原因与接入办法，不假装检索成功 -->
    <div v-else-if="unavailable" class="rounded-md border border-border bg-muted/40 px-4 py-3.5">
      <p class="text-[13px] font-medium text-foreground">当前无法检索公开网页</p>
      <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">
        检索源尚未接入，或联网网关未放开。接入方式：自建检索服务（SearXNG）在部署配置中填写服务地址，该服务部署在内网，无需凭据；
        也可启用博查网页检索并在下方检索源中配置凭据。接入完成后此处会显示为可用，无需改动代码。
      </p>
    </div>

    <!-- 其他错误 -->
    <ErrorNotice v-else-if="failText" :error="new Error(failText)" @retry="run" />

    <!-- 结果：逐家投标人 -->
    <div v-else-if="reply" class="space-y-3">
      <p class="text-xs text-muted-foreground">
        检索完成 <span class="num">{{ reply.items.length }}</span> 家，结果来自 {{ reply.backend || '检索服务' }}。
        网页摘要只作线索，不参与关系推理，也不直接进入结论；引用时附原文链接。
      </p>

      <div
        v-for="item in reply.items"
        :key="item.bidder_id"
        class="rounded-md border border-border bg-card"
      >
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-2.5">
          <p class="text-[13px] font-medium text-foreground">{{ item.bidder_name }}</p>
          <span
            v-if="!item.ok"
            class="inline-flex items-center gap-1.5 rounded-full border border-grade-suspect-border bg-grade-suspect-bg px-2 py-0.5 text-xs text-grade-suspect"
          >
            <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
            没有检索到：{{ item.error }}
          </span>
          <span v-else class="num text-xs text-muted-foreground">命中 {{ item.hits.length }} 条网页</span>
        </div>

        <p v-if="item.ok && item.hits.length === 0" class="px-4 py-3 text-xs text-muted-foreground">
          检索服务正常返回，但没有查到与这家投标人相关的公开网页。
        </p>

        <ul v-else-if="item.ok" class="divide-y divide-border">
          <li v-for="(hit, index) in item.hits" :key="`${item.bidder_id}-${index}`" class="px-4 py-3">
            <div class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
              <a
                :href="hit.url"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex min-w-0 items-center gap-1 text-[13px] font-medium text-primary hover:underline"
              >
                <span class="truncate">{{ hit.title || hit.url }}</span>
                <ExternalLink class="size-3 shrink-0" :stroke-width="1.75" aria-hidden="true" />
              </a>
              <span v-if="hit.site" class="shrink-0 text-xs text-muted-foreground">{{ hit.site }}</span>
            </div>
            <p class="mt-1 line-clamp-2 text-xs leading-[1.65] text-muted-foreground" :title="hit.snippet">{{ hit.snippet }}</p>
          </li>
        </ul>
      </div>

      <Button variant="outline" size="sm" :disabled="running" @click="run">
        <RotateCcw class="size-3.5" :stroke-width="1.75" />
        再检索一次
      </Button>
    </div>
  </div>
</template>
