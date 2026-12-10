<script setup lang="ts">
/**
 * 右下角的常驻助手：与智能体页共用同一个流式对话内核（ChatThread + useChatStream）。
 * 回答逐字出现、工具轨迹逐条出现、可停止；问答落库，智能体页的会话记录里能回看。
 * 浮标里带「展开到智能体页」的入口：在项目页里打开会带上这个项目的上下文。
 */
import { Maximize2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AgentMark from '@/components/brand/AgentMark.vue'
import ChatThread from '@/components/assistant/ChatThread.vue'
import { useProjects } from '@/composables/useData'

const route = useRoute()
const router = useRouter()
const { data: projectsData } = useProjects()

const open = ref(false)
const thread = ref<InstanceType<typeof ChatThread> | null>(null)
const sending = computed(() => thread.value?.sending ?? false)

/** 还没有回答时的快捷提问 */
const QUICK_PROMPTS = ['围标串标有哪九类特征', '关联组是如何认定的', '风险分析报告如何导出']

const INTRO = '慧眼智能体已就绪。九类特征、关联组、某条线索的依据均可提问；回答只引用已有分析结果。'

/** 证据编号要带路：优先当前所在的项目页，其次这条回答和前一问里提到的项目名 */
function resolveProjectId(index: number): string {
  const onRoute = route.path.match(/^\/projects\/([^/]+)/)?.[1]
  if (onRoute) return onRoute
  const turns = thread.value?.messages ?? []
  const nearby = turns
    .slice(Math.max(0, index - 1), index + 1)
    .map((item) => item.text)
    .join('\n')
    .toLowerCase()
  for (const project of projectsData.value ?? []) {
    const name = project.name.toLowerCase()
    if (name && nearby.includes(name)) return project.id
  }
  return ''
}

/** 当前所在的项目页：展开到智能体页时带上，问答就有这个项目的上下文 */
const routeProjectId = computed(() => route.path.match(/^\/projects\/([^/]+)/)?.[1] ?? '')

function expandToAgentPage() {
  open.value = false
  void router.push({ path: '/agent', query: routeProjectId.value ? { project: routeProjectId.value } : {} })
}

function onNavigate() {
  // 线程里点了带路的入口：收起面板，页面已经跳过去
  open.value = false
}
</script>

<template>
  <div class="no-print fixed right-5 bottom-5 z-40 flex flex-col items-end gap-3">
    <!-- 面板 -->
    <Transition
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="translate-y-2 opacity-0"
      leave-active-class="transition duration-150 ease-in"
      leave-to-class="translate-y-2 opacity-0"
    >
      <section
        v-if="open"
        class="flex h-[min(620px,calc(100vh-96px))] w-[min(440px,calc(100vw-32px))] flex-col overflow-hidden rounded-screen border border-border bg-card shadow-popover"
        aria-label="智能助手"
        @keydown.esc="open = false"
      >
        <header class="flex items-center gap-3 border-b border-border px-4 py-3">
          <AgentMark :size="30" :thinking="sending" />
          <div class="min-w-0 flex-1 leading-tight">
            <p class="text-sm font-semibold text-foreground">慧眼智能体</p>
            <p class="mt-0.5 text-xs text-muted-foreground">随问随答，回答只作复核参考</p>
          </div>
          <button
            type="button"
            class="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label="展开到智能体页"
            title="展开到智能体页"
            @click="expandToAgentPage"
          >
            <Maximize2 class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
          </button>
          <button
            type="button"
            class="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label="收起助手"
            @click="open = false"
          >
            <svg viewBox="0 0 16 16" class="size-3.5" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" /></svg>
          </button>
        </header>

        <ChatThread
          ref="thread"
          :prompts="QUICK_PROMPTS"
          :intro="INTRO"
          :resolve-project-id="resolveProjectId"
          placeholder="输入问题，回车发送"
          @navigate="onNavigate"
        />
      </section>
    </Transition>

    <!-- 浮标 -->
    <button
      type="button"
      class="rounded-md shadow-popover transition-transform duration-150 hover:scale-105"
      :aria-label="open ? '收起智能助手' : '打开智能助手'"
      :title="open ? '收起智能助手' : '智能助手'"
      @click="open = !open"
    >
      <AgentMark :size="44" :thinking="sending" />
    </button>
  </div>
</template>
