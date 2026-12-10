<script setup lang="ts">
/**
 * 流式对话线程：智能体页与右下角助手共用的对话内核界面。
 * 逐字出现、工具轨迹逐条出现（进行中转圈、可展开看查了什么）、可停止；
 * 回答是纯文本，带「结论/事实/推断/建议」小标题时按段渲染，识别不出就整段呈现，不假装有结构。
 * dark 为真时画在深色示波屏上（智能体页），否则是浅色卡片（右下角浮标）。
 */
import { ArrowUp, ChevronDown, CircleAlert, LoaderCircle, Square } from '@lucide/vue'
import { defineComponent, h, computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AgentMark from '@/components/brand/AgentMark.vue'
import { useChatStream, type ChatToolTrace, type ResumeTurn } from '@/composables/useChatStream'

const props = withDefaults(
  defineProps<{
    /** 问答要带的项目上下文；空表示不限定项目 */
    projectId?: string | null
    /** 还没有提问时的快捷提问 */
    prompts?: string[]
    /** 首屏的招呼语 */
    intro?: string
    /** 画在深色示波屏上 */
    dark?: boolean
    placeholder?: string
    /** 证据编号点了去哪个项目：按消息位置解析；返回空表示带不了路 */
    resolveProjectId?: (index: number) => string
  }>(),
  { projectId: null, prompts: () => [], intro: '', dark: false, placeholder: '输入问题，回车发送', resolveProjectId: undefined },
)

const emit = defineEmits<{
  /** 消息里的入口被点：右下角浮标据此收起面板 */
  navigate: [to: string]
  /** 服务端确定了会话编号：父级刷新会话列表 */
  conversation: [id: string]
  /** 模型服务没有配好：父级给出「去配置模型服务」的路 */
  configureModels: []
}>()

const router = useRouter()
const { messages, sending, modelUnavailable, send, stop, reset, resume } = useChatStream({
  projectId: () => props.projectId ?? null,
  onConversationId: (id) => emit('conversation', id),
})

const draft = ref('')
const listEl = ref<HTMLElement | null>(null)

/** 输入框随内容长高，超过四行就滚动 */
function autosize(event: Event) {
  const el = event.target as HTMLTextAreaElement
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 132)}px`
}

function submit() {
  const content = draft.value.trim()
  if (!content || sending.value) return
  draft.value = ''
  void send(content)
}

function onKeydown(event: KeyboardEvent) {
  // Enter 发送，Shift+Enter 换行；发送中不重复发
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    submit()
  }
}

async function scrollToEnd() {
  await nextTick()
  listEl.value?.scrollTo({ top: listEl.value.scrollHeight, behavior: 'smooth' })
}

watch(
  messages,
  () => void scrollToEnd(),
  { deep: true },
)

/** 模型偶尔带 Markdown 强调符号，聊天气泡里只保留纯文字；井号可能在行首，也可能跟在一句话后面 */
function plain(text: string): string {
  return tableToLines(
    text
      .replace(/\*\*([^*]+)\*\*/g, '$1')
      .replace(/\*([^*]+)\*/g, '$1')
      .replace(/#{1,6}\s*/g, '')
      .trim(),
  )
}

/**
 * 模型偶尔还是画表格：分隔行（|---|---|）直接丢掉，数据行把竖线换成“｜”并去掉空单元格，
 * 参数里的下划线写成空格。对话里只呈现一条一行的纯文本，不露出 Markdown 代码块的形状。
 */
function tableToLines(text: string): string {
  const out: string[] = []
  for (const rawLine of text.split('\n')) {
    const line = rawLine.trim()
    if (!line.includes('|')) {
      out.push(rawLine)
      continue
    }
    if (/^\|?[\s:|-]+\|?$/.test(line)) continue  // 表格分隔行
    const cells = line
      .split('|')
      .map((cell) => cell.trim())
      .filter(Boolean)
    if (cells.length >= 2) out.push('· ' + cells.join(' ｜ '))
    else if (cells.length === 1) out.push(cells[0]!)
  }
  return out.join('\n')
}

/** 模型偶尔把小标题写在同一段里（“……。结论：”）：句末出现的段名先切到新行，分段才认得出来 */
function splitHeadings(text: string): string {
  return text.replace(/([。！？；\n])\s*(结论|事实|推断|建议)\s*[:：]/g, '$1\n$2：')
}

/** 一条回答的分段：先去掉 Markdown 符号再识别小标题 */
function sectionsOf(text: string): Section[] {
  return parseSections(splitHeadings(plain(text)))
}

function evidenceOf(index: number): string {
  return props.resolveProjectId?.(index) ?? props.projectId ?? ''
}

function goAnalysis(projectId: string) {
  void router.push(`/projects/${projectId}/analysis`)
  emit('navigate', `/projects/${projectId}/analysis`)
}

function goModels() {
  emit('configureModels')
  void router.push({ path: '/agent', query: { section: 'models' } })
  emit('navigate', '/agent?section=models')
}

/** 工具轨迹的入参展开：默认收起，点一行展开看「查了什么」 */
const openTraces = ref(new Set<ChatToolTrace>())

function toggleTrace(trace: ChatToolTrace) {
  if (!trace.argsDetail) return
  if (openTraces.value.has(trace)) openTraces.value.delete(trace)
  else openTraces.value.add(trace)
}

/** 给父级用：切到一段已有会话继续聊 */
function beginConversation(id: string, turns: ResumeTurn[]) {
  resume(id, turns)
}

/** 给父级用：新建一段会话 */
function newConversation() {
  reset()
}

/** 给父级用：代替用户发一个问题（别的页面带着问题跳过来时） */
function ask(text: string) {
  void send(text)
}

defineExpose({ beginConversation, newConversation, ask, sending, messages })

const hasUserTurn = computed(() => messages.value.some((item) => item.role === 'user'))
</script>

<script lang="ts">
/* ---------------------------------- 回答的分段 ---------------------------------- */

type SectionKind = '结论' | '事实' | '推断' | '建议'
interface Section {
  kind: SectionKind | 'plain'
  text: string
}

/** 小标题识别：行首的「结论/事实/推断/建议」后跟冒号、顿号，或整行就是标题，才算一段；
 * 避免「事实上……」这类词被误判成标题。识别不出就整段呈现，不假装有结构。 */
const HEADING_RE = /^(【?(结论|事实|推断|建议)】?)\s*[:：、．.]\s*|^(【?(结论|事实|推断|建议)】?)\s*$/

function parseSections(text: string): Section[] {
  const sections: Section[] = []
  let current: Section | null = null
  for (const rawLine of text.split('\n')) {
    const line = rawLine.trim()
    if (!line) continue
    const heading = line.match(HEADING_RE)
    if (heading) {
      if (current) sections.push(current)
      const kind = (heading[2] ?? heading[4]) as SectionKind
      current = { kind, text: line.slice(heading[0].length).trim() }
      continue
    }
    if (!current) current = { kind: 'plain', text: line }
    else current.text += `\n${line}`
  }
  if (current) sections.push(current)
  return sections
}

/* ---------------------------------- 证据编号 ---------------------------------- */

const EVIDENCE_RE = /(?<![A-Za-z0-9])(E-\d{1,3})(?!\d)/g

/**
 * 一段回答正文：证据编号渲染成可点的编号，点了去对应项目的分析页；
 * 带不到项目时编号只作展示。其余文字原样保留换行。onDark 时用屏上的亮色。
 */
const EvidenceText = defineComponent({
  name: 'EvidenceText',
  props: {
    text: { type: String, required: true },
    projectId: { type: String, default: '' },
    onDark: { type: Boolean, default: false },
  },
  emits: { go: (projectId: string) => typeof projectId === 'string' },
  setup(props, { emit }) {
    return () => {
      const nodes: ReturnType<typeof h>[] = []
      let last = 0
      const clickable = props.onDark
        ? 'num mx-0.5 font-medium text-gold-bright underline decoration-dotted underline-offset-2'
        : 'num mx-0.5 font-medium text-primary underline decoration-dotted underline-offset-2 hover:bg-primary-soft'
      for (const match of props.text.matchAll(EVIDENCE_RE)) {
        const start = match.index ?? 0
        if (start > last) nodes.push(h('span', props.text.slice(last, start)))
        const id = match[1]
        nodes.push(
          h(
            'button',
            {
              type: 'button',
              class: props.projectId ? clickable : 'num mx-0.5 font-medium text-primary',
              title: props.projectId ? '去这个项目的分析页' : undefined,
              disabled: !props.projectId,
              onClick: () => props.projectId && emit('go', props.projectId),
            },
            id,
          ),
        )
        last = start + id.length
      }
      if (last < props.text.length) nodes.push(h('span', props.text.slice(last)))
      return nodes
    }
  },
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <!-- 消息区 -->
    <div ref="listEl" class="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 sm:px-5">
      <!-- 首屏：招呼语 + 快捷提问。问过之后不再出现 -->
      <div v-if="!hasUserTurn" class="space-y-4">
        <div v-if="intro" class="flex items-start gap-3">
          <AgentMark :size="30" :bare="dark" :animate="sending ? 'working' : 'never'" class="mt-0.5 shrink-0" />
          <p class="max-w-[85%] text-[13px] leading-[1.7]" :class="dark ? 'text-ink-text' : 'text-foreground'">{{ intro }}</p>
        </div>
        <div v-if="prompts.length" class="flex flex-wrap gap-1.5 pl-[42px]">
          <button
            v-for="prompt in prompts"
            :key="prompt"
            type="button"
            class="rounded-full border px-2.5 py-1 text-xs transition-colors disabled:opacity-50"
            :class="dark ? 'border-ink-border bg-ink-2 text-ink-text-dim hover:border-gold-border hover:text-gold-bright' : 'border-border bg-background text-muted-foreground hover:border-primary/40 hover:text-primary'"
            :disabled="sending"
            @click="send(prompt)"
          >
            {{ prompt }}
          </button>
        </div>
      </div>

      <!-- 对话消息 -->
      <template v-for="(message, index) in messages" :key="index">
        <div class="flex" :class="message.role === 'user' ? 'justify-end' : 'justify-start'">
          <!-- 用户提问 -->
          <p
            v-if="message.role === 'user'"
            class="max-w-[88%] rounded-lg px-3 py-2 text-[13px] leading-[1.65] whitespace-pre-wrap"
            :class="dark ? 'bg-ink-2 text-ink-text ring-1 ring-inset ring-ink-border' : 'bg-primary text-primary-foreground'"
          >
            {{ message.text }}
          </p>

          <!-- 智能体回答 -->
          <div v-else class="min-w-0 max-w-[94%] space-y-2">
            <!-- 回答正文：能识别四段就按段渲染并上色，识别不了就整段呈现 -->
            <div v-if="message.text" class="space-y-1.5">
              <template v-if="sectionsOf(message.text).some((section) => section.kind !== 'plain')">
                <div v-for="(section, sIndex) in sectionsOf(message.text)" :key="sIndex">
                  <p
                    v-if="section.kind === '事实'"
                    class="rounded-lg px-3 py-2 text-[13px] leading-[1.7]"
                    :class="dark ? 'bg-ink-2 text-ink-text' : 'bg-muted text-foreground'"
                  >
                    <span
                      class="mr-1.5 text-[11px] font-medium tracking-[0.06em] whitespace-nowrap"
                      :class="dark ? 'text-ink-text-dim' : 'text-muted-foreground'"
                    >事实</span><span class="whitespace-pre-wrap"><EvidenceText :text="section.text" :project-id="evidenceOf(index)" :on-dark="dark" @go="goAnalysis" /></span>
                  </p>
                  <p
                    v-else-if="section.kind === '推断'"
                    class="rounded-lg px-3 py-2 text-[13px] leading-[1.7]"
                    :class="dark ? 'bg-signal-soft text-ink-text' : 'bg-primary-soft text-foreground'"
                  >
                    <span
                      class="mr-1.5 text-[11px] font-semibold tracking-[0.06em] whitespace-nowrap"
                      :class="dark ? 'text-signal' : 'text-primary'"
                    >推断</span><span class="whitespace-pre-wrap"><EvidenceText :text="section.text" :project-id="evidenceOf(index)" :on-dark="dark" @go="goAnalysis" /></span>
                  </p>
                  <p v-else class="px-1 py-1 text-[13px] leading-[1.7]" :class="dark ? 'text-ink-text' : 'text-foreground'">
                    <span
                      v-if="section.kind !== 'plain'"
                      :class="['mr-1.5 text-[11px] font-medium tracking-[0.06em] whitespace-nowrap', section.kind === '结论' ? (dark ? 'text-gold-bright' : 'text-primary') : dark ? 'text-ink-text-dim' : 'text-muted-foreground']"
                    >{{ section.kind }}</span><span class="whitespace-pre-wrap"><EvidenceText :text="section.text" :project-id="evidenceOf(index)" :on-dark="dark" @go="goAnalysis" /></span>
                  </p>
                </div>
              </template>
              <p v-else class="rounded-lg px-3 py-2 text-[13px] leading-[1.65]" :class="dark ? 'bg-ink-2 text-ink-text' : 'bg-muted text-foreground'">
                <span class="whitespace-pre-wrap"><EvidenceText :text="plain(message.text)" :project-id="evidenceOf(index)" :on-dark="dark" @go="goAnalysis" /></span>
              </p>
              <!-- 正在逐字出现：末尾一个会呼吸的光标 -->
              <span
                v-if="message.streaming"
                class="ml-0.5 inline-block h-4 w-[3px] translate-y-0.5 animate-pulse rounded-full align-middle"
                :class="dark ? 'bg-signal' : 'bg-primary'"
                aria-hidden="true"
              />
            </div>

            <!-- 没答上来：说清发生了什么。深色屏上用墨蓝底，不用浅金底（浅金底配屏上文字看不清） -->
            <div
              v-if="message.failed && message.errorNote"
              class="flex items-start gap-2 rounded-lg border px-3 py-2"
              :class="dark ? 'border-gold-border bg-ink-2' : 'border-grade-suspect-border bg-grade-suspect-bg'"
            >
              <CircleAlert
                class="mt-0.5 size-3.5 shrink-0"
                :class="dark ? 'text-gold-bright' : 'text-grade-suspect'"
                :stroke-width="1.75"
                aria-hidden="true"
              />
              <p class="text-[13px] leading-[1.65]" :class="dark ? 'text-ink-text' : 'text-foreground'">{{ message.errorNote }}</p>
            </div>

            <!-- 工具调用轨迹：这轮查了什么、几条、多快；入参可展开 -->
            <div v-if="message.tools?.length" class="space-y-1" :class="{ 'mt-1.5': !message.text }">              <div v-for="(trace, tIndex) in message.tools" :key="tIndex">
                <component
                  :is="trace.argsDetail ? 'button' : 'div'"
                  :type="trace.argsDetail ? 'button' : undefined"
                  class="flex w-full items-center gap-1.5 rounded-sm px-1.5 py-1 text-left text-[12px]"
                  :class="trace.argsDetail ? (dark ? 'cursor-pointer hover:bg-ink-2' : 'cursor-pointer hover:bg-muted') : ''"
                  :aria-expanded="trace.argsDetail ? openTraces.has(trace) : undefined"
                  @click="toggleTrace(trace)"
                >
                  <LoaderCircle
                    v-if="trace.status === 'start'"
                    :size="12"
                    :stroke-width="1.75"
                    class="shrink-0 animate-spin"
                    :class="dark ? 'text-signal' : 'text-primary'"
                    aria-hidden="true"
                  />
                  <span
                    v-else
                    class="size-1.5 shrink-0 rounded-full"
                    :class="dark ? 'bg-gold-bright' : 'bg-gold'"
                    aria-hidden="true"
                  />
                  <span class="font-medium" :class="dark ? 'text-gold-bright' : 'text-gold-strong'">{{ trace.label }}</span>
                  <span class="num" :class="dark ? 'text-ink-text-dim' : 'text-muted-foreground'">
                    <template v-if="trace.status === 'end'">
                      <template v-if="trace.resultDetail">{{ trace.resultDetail }}</template>
                      <template v-if="trace.elapsedMs != null">{{ trace.resultDetail ? ' · ' : '' }}{{ trace.elapsedMs }} 毫秒</template>
                    </template>
                    <template v-else>正在查…</template>
                  </span>
                  <ChevronDown
                    v-if="trace.argsDetail"
                    class="ml-auto size-3 shrink-0"
                    :class="[openTraces.has(trace) ? '' : 'rotate-90', dark ? 'text-ink-text-dim' : 'text-muted-foreground']"
                    :stroke-width="1.75"
                    aria-hidden="true"
                  />
                </component>
                <p
                  v-if="trace.argsDetail && openTraces.has(trace)"
                  class="mx-1.5 mb-1 border-l pl-2 text-[12px] leading-[1.6] break-all"
                  :class="dark ? 'border-ink-border text-ink-text-dim' : 'border-border text-muted-foreground'"
                >
                  {{ trace.argsDetail }}
                </p>
              </div>
            </div>

            <!-- 历史消息没有逐条轨迹，只有按工具汇总的次数：如实写「查了几次」，不装作有耗时 -->
            <p
              v-else-if="message.toolsUsed?.length"
              class="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[12px]"
              :class="dark ? 'text-ink-text-dim' : 'text-foreground-3'"
            >
              <span>查了</span>
              <span v-for="used in message.toolsUsed" :key="used.name" class="inline-flex items-center gap-1">
                <span class="font-medium" :class="dark ? 'text-gold-bright' : 'text-gold-strong'">{{ used.label }}</span>
                <span class="num">{{ used.count }}</span> 次
              </span>
            </p>
          </div>
        </div>
      </template>

      <!-- 正在想：还没有任何字与轨迹时给出状态 -->
      <p
        v-if="sending && !messages.some((item) => item.role === 'assistant' && (item.streaming || item.failed))"
        class="flex items-center gap-2 text-xs"
        :class="dark ? 'text-ink-text-dim' : 'text-muted-foreground'"
        role="status"
      >
        <LoaderCircle :size="13" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
        正在想…
      </p>
    </div>

    <!-- 模型服务没配好：说清原因，给出去处，不让人对着输入框发不出话 -->
    <div v-if="modelUnavailable" class="border-t px-4 py-2.5 sm:px-5" :class="dark ? 'border-ink-border bg-ink-2' : 'border-border bg-grade-suspect-bg'">
      <p class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] leading-[1.6]" :class="dark ? 'text-ink-text' : 'text-foreground'">
        <CircleAlert class="size-3.5 shrink-0" :class="dark ? 'text-gold-bright' : 'text-grade-suspect'" :stroke-width="1.75" aria-hidden="true" />
        模型服务还没有配置好，暂时回答不了。先去「模型服务」配好提供方、模型名与密钥。
        <button
          type="button"
          class="font-medium underline decoration-dotted underline-offset-2"
          :class="dark ? 'text-gold-bright' : 'text-primary'"
          @click="goModels"
        >
          去配置模型服务
        </button>
      </p>
    </div>

    <!-- 输入区 -->
    <form class="flex items-end gap-2 border-t p-3" :class="dark ? 'border-ink-border' : 'border-border'" @submit.prevent="submit">
      <textarea
        v-model="draft"
        rows="1"
        :placeholder="placeholder"
        class="max-h-33 min-h-9 flex-1 resize-none rounded-md border px-3 py-2 text-[13px] leading-[1.5] outline-none placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring"
        :class="dark ? 'border-ink-border bg-ink-2 text-ink-text' : 'border-input bg-background text-foreground'"
        :aria-label="placeholder"
        @keydown="onKeydown"
        @input="autosize"
      />
      <button
        v-if="sending"
        type="button"
        class="flex size-9 shrink-0 items-center justify-center rounded-md border transition-colors"
        :class="dark ? 'border-ink-border bg-ink-2 text-ink-text hover:border-gold-border hover:text-gold-bright' : 'border-border bg-card text-foreground hover:bg-muted'"
        aria-label="停止回答"
        title="停止回答"
        @click="stop()"
      >
        <Square :size="13" :stroke-width="2" />
      </button>
      <button
        v-else
        type="submit"
        class="flex size-9 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground transition-colors hover:bg-primary-hover disabled:opacity-50"
        :disabled="!draft.trim()"
        aria-label="发送"
      >
        <ArrowUp :size="16" :stroke-width="2" />
      </button>
    </form>
  </div>
</template>
