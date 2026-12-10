<script lang="ts">
/** 最近续写的会话编号：组件随分区切换重建，这个变量不随组件重建（模块级） */
let lastActiveConversation = ''
</script>

<script setup lang="ts">
/**
 * 智能体页的对话卡：深色示波屏上的真实对话。
 * 顶栏三枚状态芯片都是真值——模型服务（来自 /api/assistant/judgements 的能力三层）、
 * 全网检索（/api/web-search/status）、知识库已发布篇数（同上，取不到就不显示）。
 * 项目上下文选择器与历史会话都在这里：选中项目后问答带 project_id，地址栏 ?project= 可预选；
 * ?q= 带着问题跳进来时自动发送一次，发送后把 q 从地址栏去掉，刷新不重复发。
 */
import { History, MessageSquarePlus } from '@lucide/vue'
import { useQuery } from '@tanstack/vue-query'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import BrandMark from '@/components/brand/BrandMark.vue'
import ChatThread from '@/components/assistant/ChatThread.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { assistantConfigApi, type ConversationSummary } from '@/lib/api/assistantConfig'
import { useProjects } from '@/composables/useData'
import { useWebSearchStatus } from '@/composables/useWebSearch'
import { agentSource } from '@/lib/data'
import type { ResumeTurn } from '@/composables/useChatStream'

const route = useRoute()
const router = useRouter()

/* ---------------------------------- 项目上下文 ---------------------------------- */

const projectsQuery = useProjects()
const projectOptions = computed(() => (projectsQuery.data.value ?? []).map((item) => ({ id: item.id, name: item.name })))

/** 当前选中的项目；空串是不限定项目 */
const selectedProject = ref('')

const thread = ref<InstanceType<typeof ChatThread> | null>(null)

/** 已经自动发过的 ?q=：同一条问题只发一次，刷新或重复跳转都不重发 */
const sentQuestions = new Set<string>()

// 地址栏 ?project= 预选、?q= 自动发问。项目列表晚到也能对上；q 发完立刻从地址栏去掉。
/** 待自动发送的问题：线程挂载好之后才发（跳转落地时线程可能还没挂上） */
const pendingQuestion = ref('')

/** 自动发问要等项目上下文传进对话组件：同一个回调里刚选中项目，子组件的属性要到下一次渲染才更新，
 *  直接发会把问题发成“不限定项目”。先清掉待发内容，等 DOM 更新后再发，避免重复触发。 */
async function askPending() {
  const question = pendingQuestion.value
  if (!question) return
  pendingQuestion.value = ''
  await nextTick()
  if (!thread.value) {
    pendingQuestion.value = question  // 线程还没挂上，交给挂载后的调用
    return
  }
  thread.value.ask(question)
}

watch(
  () => [String(route.query.project ?? ''), String(route.query.q ?? ''), projectOptions.value] as const,
  ([wanted, question, options]) => {
    if (wanted && options.some((item) => item.id === wanted)) {
      if (selectedProject.value !== wanted) selectedProject.value = wanted
    } else if (wanted && options.length) {
      // 项目列表已到而编号不在里面（看不到或不存在）才当没选；列表没到先等它
      stripQueryKey('project')
    }
    if (question && !sentQuestions.has(question)) {
      // 地址里点名了项目、而项目列表还没到时先不发：这时发出去等于“不限定项目”，
      // 智能体会如实回答“没有指定项目”。等列表到了，选中项目后再发。
      if (wanted && !options.length) return
      sentQuestions.add(question)
      pendingQuestion.value = question
      stripQueryKey('q')
      // 本页已在运行时线程是现成的，等这一轮渲染完就发；刚落地时留给挂载后发
      void askPending()
    }
  },
  { immediate: true },
)

// 刚进入页面：等对话线程挂上再发
onMounted(() => askPending())

function pickProject(id: string) {
  selectedProject.value = id
  // 项目变化后旧会话不再续写：换个项目就是换个话题
  newConversation()
  syncProjectInUrl()
}

function syncProjectInUrl() {
  const query: Record<string, string> = {}
  for (const [key, value] of Object.entries(route.query)) {
    const first = Array.isArray(value) ? value[0] : value
    if (typeof first === 'string' && first && key !== 'project' && key !== 'q') query[key] = first
  }
  if (selectedProject.value) query.project = selectedProject.value
  void router.replace({ path: '/agent', query: query })
}

function stripQueryKey(key: string) {
  const query: Record<string, string> = {}
  for (const [name, value] of Object.entries(route.query)) {
    const first = Array.isArray(value) ? value[0] : value
    if (typeof first === 'string' && first && name !== key) query[name] = first
  }
  void router.replace({ path: '/agent', query: query })
}

/* ---------------------------------- 状态芯片 ---------------------------------- */

const workbenchQuery = useQuery({ queryKey: ['agent', 'workbench'], queryFn: () => agentSource.getWorkbench(), retry: false, staleTime: 30_000 })

const modelLayer = computed(() => workbenchQuery.data.value?.layers.find((layer) => layer.key === 'model'))
/** 「已接通 deepseek-flash」里取出模型名；取不到就显示后端给的原话 */
const modelChip = computed(() => {
  const layer = modelLayer.value
  if (!layer) return null
  if (layer.status === 'available') {
    const name = layer.detail.replace(/^已接通\s*/, '').trim()
    return { ok: true, text: name ? `已接通 ${name}` : '已接通' }
  }
  return { ok: false, text: layer.detail || '未配置' }
})

const searchStatusQuery = useWebSearchStatus()
const searchChip = computed(() => {
  const status = searchStatusQuery.data.value
  if (!status) return null
  if (status.available) return { ok: true, text: '可用' }
  const reason = status.backends
    .filter((item) => !item.enabled)
    .map((item) => item.reason)
    .filter(Boolean)
    .join('；')
  return { ok: false, text: `不可用${reason ? `（${reason}）` : ''}` }
})

/** 知识库已发布篇数：在能力三层的明细里；解析不到就不显示这枚芯片，不编数 */
const kbChip = computed(() => {
  const layer = workbenchQuery.data.value?.layers.find((item) => item.key === 'offline')
  const match = layer?.detail.match(/知识库已发布\s*(\d+)\s*篇/)
  return match ? { text: `已发布 ${match[1]} 篇` } : null
})

/* ---------------------------------- 快捷提问 ---------------------------------- */

const skillsQuery = useQuery({ queryKey: ['assistant', 'skills'], queryFn: () => assistantConfigApi.skills(), retry: false, staleTime: 60_000 })

/** 已启用技能对应的快捷提问：四段式作答是默认答法不单列；没见过的技能拿它的说明当问题 */
const SKILL_PROMPTS: Record<string, string> = {
  'clue-walkthrough': '选一条线索，说明原文依据、规则判定与下一步核实事项',
  'gap-advice': '这个项目还缺哪些材料，补上之后能多分析哪些特征',
  'group-briefing': '按关联组整理一段可直接汇报的说明',
}

const prompts = computed<string[]>(() => {
  const base = selectedProject.value
    ? ['这个项目哪些线索证据最充分', '两家投标人之间存在哪些关联', '下一步应当核实什么', '招标文件是否存在排他性条款']
    : ['围标串标有哪九类特征', '关联组是如何认定的', '智能体能查什么、不能改动什么', '风险分析报告如何导出']
  const fromSkills = (skillsQuery.data.value ?? [])
    .filter((skill) => skill.enabled && SKILL_PROMPTS[skill.key])
    .map((skill) => SKILL_PROMPTS[skill.key]!)
    .filter((prompt) => (selectedProject.value ? true : prompt.includes('这个项目') === false))
  const seen = new Set(base)
  for (const prompt of fromSkills) if (seen.size < 6 && !seen.has(prompt)) seen.add(prompt)
  return [...seen].slice(0, 6)
})

/* ---------------------------------- 历史会话 ---------------------------------- */

const conversationsQuery = useQuery({
  queryKey: ['assistant', 'conversations'],
  queryFn: () => assistantConfigApi.conversations(),
  staleTime: 10_000,
})
const conversations = computed<ConversationSummary[]>(() => conversationsQuery.data.value ?? [])

/** 正在续写的会话：与线程内的会话编号保持一致 */
const activeConversation = ref('')

/** 回到本分区时只自动接上一次 */
let autoResumed = false

const pickingConversation = ref(false)

async function pickConversation(id: string) {
  if (pickingConversation.value) return
  if (!id) {
    newConversation()
    return
  }
  pickingConversation.value = true
  try {
    const turns = await assistantConfigApi.conversation(id)
    thread.value?.beginConversation(
      id,
      turns.map<ResumeTurn>((item) => ({ role: item.role, text: item.text, tools: item.tools })),
    )
    activeConversation.value = id
    lastActiveConversation = id
    // 续写哪段会话就回到哪个项目的上下文
    const summary = conversations.value.find((item) => item.id === id)
    if (summary?.project_id && projectOptions.value.some((item) => item.id === summary.project_id)) {
      selectedProject.value = summary.project_id
    }
  } finally {
    pickingConversation.value = false
  }
}

// 回到本分区时接上刚才那段会话；列表里找不到（被删了）就保持新会话
watch(
  conversations,
  (list) => {
    if (autoResumed || !lastActiveConversation || activeConversation.value) return
    if (list.some((item) => item.id === lastActiveConversation)) {
      autoResumed = true
      void pickConversation(lastActiveConversation)
    }
  },
  { immediate: true },
)

function newConversation() {
  thread.value?.newConversation()
  activeConversation.value = ''
  lastActiveConversation = ''
  autoResumed = false
  refreshConversations()
}

function refreshConversations() {
  void conversationsQuery.refetch()
}

function shortTime(iso: string | null): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/* ---------------------------------- ?q= 自动发问 ---------------------------------- */

// ?q= 的处理在上面的 watch 里：预选项目后自动发送一次，发完立刻从地址栏去掉，刷新页面不会重复发。
const intro = '慧眼智能体已就绪。选择项目后，可围绕线索、关联组与下一步核实事项提问；回答只引用已有分析结果，不改动任何数据。'
</script>

<template>
  <section class="scope flex h-[min(700px,calc(100dvh-290px))] min-h-[460px] flex-col" aria-label="与智能体对话">
    <!-- 顶栏：眼睛标志 + 名字 + 状态芯片 -->
    <header class="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-ink-border px-4 py-2.5 sm:px-5">
      <span class="flex items-center gap-2.5">
        <!-- 只留眼睛：bare 去底板，compact 去字标，字标由旁边的标题承担 -->
        <BrandMark :size="26" compact bare />
        <span class="text-sm font-semibold whitespace-nowrap text-ink-text">慧眼智能体</span>
      </span>

      <span class="hidden h-4 w-px bg-ink-border sm:block" aria-hidden="true" />

      <!-- 真实状态芯片 -->
      <div class="flex min-w-0 flex-wrap items-center gap-1.5">
        <span
          v-if="modelChip"
          class="inline-flex max-w-[240px] items-center gap-1.5 rounded-full border px-2 py-0.5 text-[12px]"
          :class="modelChip.ok ? 'border-gold-border text-gold-bright' : 'border-ink-border text-ink-text-dim'"
          :title="modelChip.text"
        >
          <span class="size-1.5 shrink-0 rounded-full" :class="modelChip.ok ? 'bg-gold-bright' : 'bg-ink-text-dim'" aria-hidden="true" />
          <span class="truncate">模型服务 · {{ modelChip.text }}</span>
        </span>
        <span
          v-else-if="workbenchQuery.isPending.value"
          class="inline-flex h-5 w-28 items-center rounded-full border border-ink-border px-2"
        >
          <Skeleton class="h-2.5 w-full bg-ink-2" />
        </span>
        <span
          v-if="searchChip"
          class="inline-flex max-w-[260px] items-center gap-1.5 rounded-full border px-2 py-0.5 text-[12px]"
          :class="searchChip.ok ? 'border-gold-border text-gold-bright' : 'border-ink-border text-ink-text-dim'"
          :title="searchChip.text"
        >
          <span class="size-1.5 shrink-0 rounded-full" :class="searchChip.ok ? 'bg-gold-bright' : 'bg-ink-text-dim'" aria-hidden="true" />
          <span class="truncate">全网检索 · {{ searchChip.text }}</span>
        </span>
        <span
          v-if="kbChip"
          class="inline-flex items-center gap-1.5 rounded-full border border-ink-border px-2 py-0.5 text-[12px] text-ink-text-dim"
        >
          <span class="size-1.5 shrink-0 rounded-full bg-gold-bright" aria-hidden="true" />
          知识库 · {{ kbChip.text }}
        </span>
      </div>

      <!-- 项目上下文 + 历史会话 -->
      <div class="ml-auto flex items-center gap-2">
        <select
          :value="selectedProject"
          class="h-8 max-w-[220px] rounded-sm border border-ink-border bg-ink-2 px-2 text-xs text-ink-text outline-none"
          aria-label="问答的项目上下文"
          @change="pickProject(($event.target as HTMLSelectElement).value)"
        >
          <option value="">不限定项目</option>
          <option v-for="item in projectOptions" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>

        <span class="flex items-center gap-1 text-ink-text-dim" title="历史会话">
          <History class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
          <select
            :value="activeConversation"
            class="h-8 max-w-[170px] rounded-sm border border-ink-border bg-ink-2 px-2 text-xs text-ink-text outline-none"
            aria-label="继续一段历史会话"
            :disabled="conversations.length === 0"
            @change="pickConversation(($event.target as HTMLSelectElement).value)"
          >
            <option value="">新会话</option>
            <option v-for="item in conversations" :key="item.id" :value="item.id" :title="item.title">
              {{ item.title }}（{{ shortTime(item.updated_at) }}）
            </option>
          </select>
        </span>

        <button
          type="button"
          class="flex size-8 shrink-0 items-center justify-center rounded-sm border border-ink-border bg-ink-2 text-ink-text-dim transition-colors hover:border-gold-border hover:text-gold-bright"
          aria-label="新建会话"
          title="新建会话"
          @click="newConversation"
        >
          <MessageSquarePlus class="size-4" :stroke-width="1.75" aria-hidden="true" />
        </button>
      </div>
    </header>

    <!-- 正在取会话列表时的细进度：只压住选择器，不挡对话 -->
    <div v-if="pickingConversation" class="h-0.5 w-full overflow-hidden bg-ink-2" role="status">
      <div class="h-full w-1/3 animate-pulse bg-signal" />
    </div>

    <ChatThread
      ref="thread"
      dark
      :project-id="selectedProject || null"
      :prompts="prompts"
      :intro="intro"
      placeholder="输入问题：线索、关联组、下一步核实事项…"
      @conversation="(id: string) => { activeConversation = id; refreshConversations() }"
    />
  </section>
</template>
