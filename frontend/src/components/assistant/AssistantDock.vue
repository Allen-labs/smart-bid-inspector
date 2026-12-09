<script setup lang="ts">
/**
 * 右下角的常驻助手：随问随答，可带路。
 * 回答分四段（结论、事实、推断、建议）：后端返回带这四个小标题的文字时按段渲染并上色，
 * 事实与推断用不同底色；识别不出分段就整段呈现，不假装有结构。
 * 回答里的证据编号点了带路：去那个项目的分析页；带不到项目就只作为编号展示。
 * 面板只是对话：不落库，离开页面就没了。
 */
import { ArrowUp, CircleAlert, LoaderCircle } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AgentMark from '@/components/brand/AgentMark.vue'
import { useProjects } from '@/composables/useData'
import { errorText } from '@/lib/api'
import { actionLabel, assistantApi } from '@/lib/api/assistant'
import { TOOL_LABEL } from '@/lib/api/assistant'
import type { ChatAction, ChatToolUse } from '@/lib/api/assistant'

interface ChatMessage {
  role: 'user' | 'assistant'
  text: string
  /** 助手建议的去处：点按直达 */
  actions?: ChatAction[]
  /** 出错时的说明：说清发生了什么 */
  failed?: boolean
  /** 这一轮真查过什么：工具名与条数 */
  tools?: ChatToolUse[]
}

/* ---------------------------------- 组件状态 ---------------------------------- */

const route = useRoute()
const router = useRouter()
const { data: projectsData } = useProjects()

const open = ref(false)
const draft = ref('')
const sending = ref(false)
const listEl = ref<HTMLElement | null>(null)
const messages = ref<ChatMessage[]>([
  {
    role: 'assistant',
    text: '你好，我是慧眼识标的助手。九类特征、关联组、某条线索的依据，都可以问我。',
  },
])

/** 常问的问题：还没有回答时显示 */
const QUICK_PROMPTS = ['围标串标有哪九类特征？', '关联组是怎么定的？', '怎么导出风险分析报告？']

/** 助手回答的分段，供模板渲染 */
const sectionsOf = (message: ChatMessage) => parseSections(message.text)

async function scrollToEnd() {
  await nextTick()
  listEl.value?.scrollTo({ top: listEl.value.scrollHeight, behavior: 'smooth' })
}

watch(sending, () => void scrollToEnd())

/** 模型偶尔带 Markdown 强调符号，聊天气泡里只保留纯文字 */
function plain(text: string): string {
  return text.replace(/\*\*([^*]+)\*\*/g, '$1').replace(/\*([^*]+)\*/g, '$1').replace(/^#{1,4}\s*/gm, '').trim()
}

function push(message: ChatMessage) {
  messages.value.push(message)
  void scrollToEnd()
}

/** 证据编号要带路，先得知道说的是哪个项目：优先当前所在的项目页，其次这条回答和前一问里提到的项目名 */
function projectIdOf(index: number): string {
  const onRoute = route.path.match(/^\/projects\/([^/]+)/)?.[1]
  if (onRoute) return onRoute
  const nearby = messages.value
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

function goAnalysis(projectId: string) {
  open.value = false
  void router.push(`/projects/${projectId}/analysis`)
}

async function send(text: string) {
  const content = text.trim()
  if (!content || sending.value) return
  draft.value = ''
  push({ role: 'user', text: content })
  sending.value = true
  try {
    const reply = await assistantApi.chat(
      content,
      messages.value
        .filter((item) => !item.failed)
        .slice(-8)
        .map((item) => ({ role: item.role, text: item.text })),
    )
    const answer = plain(reply.text ?? '')
    push({
      role: 'assistant',
      text: answer || '这个问题我还没有把握。换个问法再问一次，或先去项目页直接看分析结果。',
      actions: reply.actions ?? [],
      tools: reply.tools ?? [],
    })
  } catch (reason) {
    push({
      role: 'assistant',
      failed: true,
      text: `这次没有答上来：${errorText(reason)}。可以稍后再问一次；下面的入口可以直接去。`,
      actions: [
        { label: '项目', to: '/projects' },
        { label: '智能体', to: '/agent' },
      ],
    })
  } finally {
    sending.value = false
  }
}

function go(to: string) {
  open.value = false
  void router.push(to)
}

const hasReplies = computed(() => messages.value.some((item, index) => item.role === 'assistant' && index > 0))
</script>

<script lang="ts">
import { defineComponent, h } from 'vue'

/* ---------------------------------- 回答的分段 ---------------------------------- */

type SectionKind = '结论' | '事实' | '推断' | '建议'
interface Section {
  kind: SectionKind | 'plain'
  text: string
}

/** 小标题识别：行首的“结论/事实/推断/建议”后跟冒号、顿号，或整行就是标题，才算一段；
 * 避免“事实上……”这类词被误判成标题。识别不出就整段呈现，不假装有结构。 */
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
 * 带不到项目时编号只作展示。其余文字原样保留换行。
 */
const EvidenceText = defineComponent({
  name: 'EvidenceText',
  props: {
    text: { type: String, required: true },
    projectId: { type: String, default: '' },
  },
  emits: { go: (projectId: string) => typeof projectId === 'string' },
  setup(props, { emit }) {
    return () => {
      const nodes: ReturnType<typeof h>[] = []
      let last = 0
      for (const match of props.text.matchAll(EVIDENCE_RE)) {
        const start = match.index ?? 0
        if (start > last) nodes.push(h('span', props.text.slice(last, start)))
        const id = match[1]
        nodes.push(
          h(
            'button',
            {
              type: 'button',
              class: props.projectId
                ? 'num mx-0.5 font-medium text-primary underline decoration-dotted underline-offset-2 hover:bg-primary-soft'
                : 'num mx-0.5 font-medium text-primary',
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
        class="flex h-[min(600px,calc(100vh-96px))] w-[min(420px,calc(100vw-32px))] flex-col overflow-hidden rounded-screen border border-border bg-card shadow-popover"
        aria-label="智能助手"
        @keydown.esc="open = false"
      >
        <header class="flex items-center gap-3 border-b border-border px-4 py-3">
          <AgentMark :size="30" :thinking="sending" />
          <div class="min-w-0 flex-1 leading-tight">
            <p class="text-sm font-semibold text-foreground">智能助手</p>
            <p class="mt-0.5 text-xs text-muted-foreground">随问随答，回答只作复核参考</p>
          </div>
          <button
            type="button"
            class="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label="收起助手"
            @click="open = false"
          >
            <svg viewBox="0 0 16 16" class="size-3.5" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" /></svg>
          </button>
        </header>

        <div ref="listEl" class="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
          <div
            v-for="(message, index) in messages"
            :key="index"
            class="flex"
            :class="message.role === 'user' ? 'justify-end' : 'justify-start'"
          >
            <div class="min-w-0 max-w-[92%]">
              <!-- 用户提问 -->
              <p
                v-if="message.role === 'user'"
                class="rounded-lg bg-primary px-3 py-2 text-[13px] leading-[1.65] whitespace-pre-wrap text-primary-foreground"
              >
                {{ message.text }}
              </p>

              <!-- 出错：说清发生了什么 -->
              <div v-else-if="message.failed" class="rounded-lg border border-grade-suspect-border bg-grade-suspect-bg px-3 py-2">
                <p class="flex items-start gap-2 text-[13px] leading-[1.65] text-foreground">
                  <CircleAlert class="mt-0.5 size-3.5 shrink-0 text-grade-suspect" :stroke-width="1.75" aria-hidden="true" />
                  {{ message.text }}
                </p>
              </div>

              <!-- 助手回答：能识别四段就按段渲染并上色，识别不了就整段呈现 -->
              <div v-else class="space-y-1.5">
                <template v-if="sectionsOf(message).some((section) => section.kind !== 'plain')">
                  <div v-for="(section, sIndex) in sectionsOf(message)" :key="sIndex">
                    <p
                      v-if="section.kind === '事实'"
                      class="rounded-lg bg-muted px-3 py-2 text-[13px] leading-[1.7] text-foreground"
                    >
                      <span class="mr-1.5 text-[11px] font-medium tracking-[0.06em] whitespace-nowrap text-muted-foreground">事实</span><EvidenceText
                        :text="section.text"
                        :project-id="projectIdOf(index)"
                        @go="goAnalysis"
                      />
                    </p>
                    <p
                      v-else-if="section.kind === '推断'"
                      class="rounded-lg bg-primary-soft px-3 py-2 text-[13px] leading-[1.7] text-foreground"
                    >
                      <span class="mr-1.5 text-[11px] font-semibold tracking-[0.06em] whitespace-nowrap text-primary">推断</span><EvidenceText
                        :text="section.text"
                        :project-id="projectIdOf(index)"
                        @go="goAnalysis"
                      />
                    </p>
                    <p v-else class="px-1 py-1 text-[13px] leading-[1.7] text-foreground">
                      <span
                        :class="['mr-1.5 text-[11px] font-medium tracking-[0.06em] whitespace-nowrap', section.kind === '结论' ? 'text-primary' : 'text-muted-foreground']"
                      >{{ section.kind }}</span><EvidenceText
                        :text="section.text"
                        :project-id="projectIdOf(index)"
                        @go="goAnalysis"
                      />
                    </p>
                  </div>
                </template>
                <p
                  v-else
                  class="rounded-lg bg-muted px-3 py-2 text-[13px] leading-[1.65] text-foreground"
                >
                  <EvidenceText :text="message.text" :project-id="projectIdOf(index)" @go="goAnalysis" />
                </p>
              </div>

              <!-- 这一轮查过什么：查了几条写清楚，回答里的事实才有来源 -->
              <p v-if="message.tools?.length" class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[12px] text-foreground-3">
                <span>查了</span>
                <span v-for="tool in message.tools" :key="tool.tool" class="inline-flex items-center gap-1">
                  {{ TOOL_LABEL[tool.tool] ?? tool.tool }}
                  <span class="num">{{ tool.items }}</span> 条
                </span>
              </p>

              <!-- 带路的入口 -->
              <div v-if="message.actions?.length" class="mt-1.5 flex flex-wrap gap-1.5">
                <button
                  v-for="action in message.actions"
                  :key="action.to"
                  type="button"
                  class="rounded-full border border-border bg-card px-2.5 py-1 text-xs text-primary transition-colors hover:bg-primary-soft"
                  @click="go(action.to)"
                >
                  {{ actionLabel(action) }}
                </button>
              </div>
            </div>
          </div>

          <p v-if="sending" class="flex items-center gap-2 text-xs text-muted-foreground" role="status">
            <LoaderCircle :size="13" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            正在想…
          </p>
        </div>

        <div v-if="!hasReplies" class="flex flex-wrap gap-1.5 border-t border-border px-4 pt-3">
          <button
            v-for="prompt in QUICK_PROMPTS"
            :key="prompt"
            type="button"
            class="rounded-full border border-border bg-background px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-primary"
            @click="send(prompt)"
          >
            {{ prompt }}
          </button>
        </div>

        <form class="flex items-end gap-2 p-3" @submit.prevent="send(draft)">
          <textarea
            v-model="draft"
            rows="1"
            placeholder="输入问题，回车发送"
            class="max-h-28 min-h-9 flex-1 resize-none rounded-md border border-input bg-background px-3 py-2 text-[13px] leading-[1.5] outline-none placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring"
            aria-label="问助手"
            @keydown.enter.exact.prevent="send(draft)"
          />
          <button
            type="submit"
            class="flex size-9 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground transition-colors hover:bg-primary-hover disabled:opacity-50"
            :disabled="!draft.trim() || sending"
            aria-label="发送"
          >
            <ArrowUp :size="16" :stroke-width="2" />
          </button>
        </form>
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
