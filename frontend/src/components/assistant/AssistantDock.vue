<script setup lang="ts">
/**
 * 全站唯一的智能体对话入口：布局内的右侧栏，在任何页面都能用。
 *
 * 三件事在这里处理：
 *   1. 认得当前页面：在项目里打开就带上这个项目的上下文；页面上正在看线索、关联组、一条条款时，
 *      点“向智能体提问”把正在看的对象一并带过去（lib/assistantBridge）。
 *   2. 会话隔离：每个项目一段会话、不限定项目一段会话，互不串；切换项目就切换会话。
 *   3. 持久化：会话与消息都在服务端，会话编号记在本地，换页、刷新、重新登录后都能接着聊。
 *
 * 与项目里的抽屉、弹窗不冲突：面板在布局内独立占宽，按 Esc 收起，不遮挡正文、不锁滚动。
 */
import { Maximize2, MessageSquarePlus, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AgentMark from '@/components/brand/AgentMark.vue'
import ChatThread from '@/components/assistant/ChatThread.vue'
import { assistantConfigApi, type ConversationMessage } from '@/lib/api/assistantConfig'
import { useProject, useProjects } from '@/composables/useData'
import type { ResumeTurn } from '@/composables/useChatStream'
import { onAssistant, type AssistantContext } from '@/lib/assistantBridge'

const route = useRoute()
const router = useRouter()

const open = ref(false)
const thread = ref<InstanceType<typeof ChatThread> | null>(null)
const sending = computed(() => thread.value?.sending ?? false)

/* ---------------------------------- 会话：按项目隔离，编号存本地 ---------------------------------- */

const STORE_PREFIX = 'sbi:chat:'
const storeKey = (scope: string): string => `${STORE_PREFIX}${scope}`
const readScope = (scope: string): string => {
  try {
    return localStorage.getItem(storeKey(scope)) ?? ''
  } catch {
    return ''
  }
}
const writeScope = (scope: string, conversationId: string): void => {
  try {
    if (conversationId) localStorage.setItem(storeKey(scope), conversationId)
    else localStorage.removeItem(storeKey(scope))
  } catch {
    // 本地存储不可用（隐私模式）：会话仍在服务端，只是下次不自动接上
  }
}

/** 当前会话属于哪个范围：项目编号；空串表示不限定项目 */
const projectIdOfRoute = (): string => (route.name === 'project' ? String(route.params.id ?? '') : '')
const scope = ref(projectIdOfRoute() || 'global')

/** 页面点名要问哪个项目：从项目页点“向智能体提问”时锁定，收起面板后解除 */
const pinnedProject = ref('')
const projectId = computed(() => pinnedProject.value || (scope.value === 'global' ? '' : scope.value))

// 顶栏只借一个项目名：单查这一个项目，不必把整张项目列表连同每项的运行与线索都拉下来。
// 面板里的项目切换下拉确实要整张列表，那就等面板打开再取。
const { data: projectDetail } = useProject(projectId)
const { data: projectsData } = useProjects(() => open.value)

const projectName = computed(() => {
  if (!projectId.value) return ''
  return projectDetail.value?.name ?? '当前项目'
})

/** 正在看的对象：标题显示在顶栏，发问时作为上下文一起带过去 */
const context = ref<AssistantContext | null>(null)

/** 已接上的会话编号：切换范围或新建时清空 */
const conversationId = ref('')
let resumeToken = 0

/** 按当前范围接上服务端已存的会话；会话被删了就保持新会话 */
async function restore() {
  const id = readScope(projectId.value || 'global')
  conversationId.value = id
  if (!id || !thread.value) return
  const token = ++resumeToken
  try {
    const turns = await assistantConfigApi.conversation(id)
    if (token !== resumeToken) return
    const mapped = turns
      .filter((item: ConversationMessage) => item.text.trim())
      .map<ResumeTurn>((item) => ({ role: item.role, text: item.text, tools: item.tools }))
    thread.value.beginConversation(id, mapped)
  } catch {
    // 服务端没有这段会话了：清掉本地记录，从新会话开始
    if (token === resumeToken) writeScope(projectId.value || 'global', '')
    conversationId.value = ''
  }
}

function newConversation() {
  conversationId.value = ''
  writeScope(projectId.value || 'global', '')
  thread.value?.newConversation()
  context.value = null
}

function pickProject(id: string) {
  pinnedProject.value = ''
  scope.value = id || 'global'
  context.value = null
  void nextTick(() => restore())
}

/* ---------------------------------- 当前页面的项目 ---------------------------------- */

const routeProjectId = computed(() => projectIdOfRoute())

watch(
  routeProjectId,
  (id) => {
    if (pinnedProject.value) return
    const next = id || 'global'
    if (next === scope.value) return
    scope.value = next
    context.value = null
    void nextTick(() => restore())
  },
)

/* ---------------------------------- 快捷提问 ---------------------------------- */

const QUICK_PROMPTS = computed(() =>
  projectId.value
    ? ['这个项目哪几条线索最硬', '两家投标人之间存在哪些关联', '下一步先核实什么']
    : ['围标串标有哪八项特征', '关联组是如何认定的', '风险分析报告如何导出'],
)

const intro = computed(() =>
  projectId.value
    ? `正在看「${projectName.value}」。可以问这个项目的线索、关联组与下一步核实事项；回答只引用已有分析结果，不改动任何数据。`
    : '慧眼智能体已就绪。八项特征、关联组、线索依据均可提问；在项目里打开时自动带上那个项目的上下文。',
)

/** 证据编号要带路：优先当前项目，其次这条回答和前一问里提到的项目名 */
function resolveProjectId(index: number): string {
  if (projectId.value) return projectId.value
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

/* ---------------------------------- 页面来叫：打开并带上下文 ---------------------------------- */

/** 带上下文时问题前面加一句“我正在看什么”，后端据此把话题对准这条线索 */
function questionWithContext(question: string): string {
  const now = context.value
  if (!now) return question
  return `我正在看${now.label}（${now.kind === 'clue' ? '线索' : now.kind === 'group' ? '关联组' : now.kind === 'trait' ? '一项特征' : now.kind === 'document' ? '一份材料' : now.kind === 'rule' ? '一条规则' : '一次分析'}）。${question}`
}

let pendingQuestion = ''

async function askWithContext(question: string) {
  pendingQuestion = question
  open.value = true
  await nextTick()
  await nextTick()
  const text = pendingQuestion
  pendingQuestion = ''
  if (!text || !thread.value) return
  void thread.value.ask(questionWithContext(text))
}

const off = onAssistant((request) => {
  if (request.projectId !== undefined) {
    pinnedProject.value = request.projectId ?? ''
    if (request.projectId) scope.value = request.projectId
  }
  context.value = request.context ?? null
  if (request.question) void askWithContext(request.question)
  else open.value = true
})
onBeforeUnmount(off)

/* ---------------------------------- 展开到智能体页 ---------------------------------- */

function expandToAgentPage() {
  open.value = false
  void router.push({ path: '/agent', query: projectId.value ? { project: projectId.value } : {} })
}

function onNavigate() {
  open.value = false
}

/* ---------------------------------- 挂载时接上会话 ---------------------------------- */

onMounted(() => {
  // 线程是子组件，挂载顺序上晚一步：等它挂上再尽量把上一次的会话接回来
  void nextTick(() => restore())
  window.setTimeout(() => {
    if (!conversationId.value) void restore()
  }, 400)
})

// 面板每次打开都把消息拉到底：回到上次聊到的位置
watch(open, (value) => {
  if (value) void nextTick(() => thread.value?.scrollToLatest?.())
})
</script>

<template>
  <aside
    class="no-print flex h-screen shrink-0 bg-card"
    :class="open ? 'w-[380px] max-xl:w-[340px] max-sm:w-[calc(100vw-48px)]' : 'w-12 border-l border-border'"
    aria-label="智能助手区域"
  >
    <Transition
      enter-active-class="transition duration-200 ease-out"
      enter-from-class="translate-y-2 opacity-0"
      leave-active-class="transition duration-150 ease-in"
      leave-to-class="translate-y-2 opacity-0"
    >
      <section
        v-if="open"
        class="flex h-full w-full min-w-0 flex-col overflow-hidden border-l border-border bg-card"
        aria-label="智能助手"
        @keydown.esc="open = false"
      >
        <header class="flex items-center gap-3 border-b border-border px-4 py-3">
          <AgentMark :size="30" :thinking="sending" />
          <div class="min-w-0 flex-1 leading-tight">
            <p class="flex items-center gap-2 text-sm font-semibold text-foreground">
              慧眼智能体
              <span v-if="projectName" class="max-w-[160px] truncate rounded-full bg-muted px-2 py-0.5 text-[12px] font-normal text-muted-foreground" :title="projectName">
                {{ projectName }}
              </span>
            </p>
            <p class="mt-0.5 truncate text-xs text-muted-foreground">
              <template v-if="context">正在看 {{ context.label }}</template>
              <template v-else>{{ projectId ? '围绕这个项目的线索与关联组' : '随问随答，回答只作复核参考' }}</template>
            </p>
          </div>
          <button
            type="button"
            class="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label="新建会话"
            title="新建会话"
            @click="newConversation"
          >
            <MessageSquarePlus class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
          </button>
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
            <X class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
          </button>
        </header>

        <!-- 项目与上下文：在哪问、在看什么，写在面板上，切换不必离开面板 -->
        <div class="flex flex-wrap items-center gap-2 border-b border-border bg-muted/30 px-4 py-2">
          <label class="sr-only" for="assistant-scope">问答的项目</label>
          <select
            id="assistant-scope"
            :value="projectId"
            class="h-7 max-w-[220px] rounded-sm border border-border bg-card px-2 text-xs text-foreground outline-none"
            @change="pickProject(($event.target as HTMLSelectElement).value)"
          >
            <option value="">不限定项目</option>
            <option v-for="item in projectsData ?? []" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
          <span v-if="context" class="inline-flex min-w-0 max-w-[240px] items-center gap-1 rounded-full border border-border bg-primary-soft px-2 py-0.5 text-[12px] text-primary">
            <span class="truncate">{{ context.label }}</span>
            <button type="button" class="shrink-0 opacity-70 hover:opacity-100" aria-label="清除上下文" @click="context = null"><X class="size-3" :stroke-width="2" /></button>
          </span>
        </div>

        <ChatThread
          ref="thread"
          :project-id="projectId || null"
          :prompts="QUICK_PROMPTS"
          :intro="intro"
          :resolve-project-id="resolveProjectId"
          placeholder="输入问题：线索、关联组、下一步核实事项…"
          @navigate="onNavigate"
          @conversation="(id: string) => { conversationId = id; writeScope(projectId || 'global', id) }"
        />
      </section>
    </Transition>

    <!-- 布局内入口：始终占位，不覆盖列表、表格或正文 -->
    <button
      v-if="!open"
      type="button"
      class="flex w-12 flex-1 flex-col items-center justify-center gap-3 text-muted-foreground transition-colors hover:bg-primary-soft hover:text-primary"
      aria-label="打开智能助手"
      title="智能助手"
      @click="open = true"
    >
      <AgentMark :size="36" :thinking="sending" />
      <span class="text-xs font-medium [writing-mode:vertical-rl]">智能助手</span>
    </button>
  </aside>
</template>
