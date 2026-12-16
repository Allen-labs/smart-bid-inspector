<script setup lang="ts">
/**
 * 对照工作台：三种原件对照集中在一处——
 *   文本对照：两家/三家投标文件的相近段落并排，原文上下文里用红虚框圈出、连线对齐；
 *   属性对照：两份投标文件的文档属性逐项并排，点一行同步看这一项的模型意见与下一步核实；
 *   响应对照：招标要求与某一家投标人的响应逐条对照，左侧要求清单、右侧原文上下文。
 * 支持浏览器原生全屏，便于投屏逐条过；原文可随时用全站阅读器打开。
 */
import { ChevronDown, Columns2, Expand, FileText, Minimize2, Scale } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradePill from '@/components/common/GradePill.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useAnalysis, useMaterials } from '@/composables/useData'
import { compareApi, runsApi } from '@/lib/api/inspection'
import { documentsApi } from '@/lib/api/project'
import { shortNames } from '@/lib/names'
import type { Clue } from '@/lib/types/analysis'
import type { CompareResult, Matrix, Verdict } from '@/lib/types'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'

const props = defineProps<{ projectId: string; runId?: string }>()
const router = useRouter()
const viewer = useDocumentViewer()

/* ---------------------------------- 基础数据 ---------------------------------- */

const materials = useMaterials(() => props.projectId)
const analysis = useAnalysis(() => props.projectId, () => props.runId)

const bidders = computed(() => materials.data.value?.bidders ?? [])
const shortOf = computed(() => shortNames(bidders.value.map((bidder) => ({ id: bidder.id, label: bidder.name }))))
const short = (name: string): string => {
  const found = bidders.value.find((bidder) => bidder.name === name)
  return found ? (shortOf.value[found.id] ?? name) : name
}

type Mode = 'text' | 'props' | 'response'
const mode = ref<Mode>('text')
const MODES: Array<{ value: Mode; label: string }> = [
  { value: 'text', label: '文本对照' },
  { value: 'props', label: '属性对照' },
  { value: 'response', label: '响应对照' },
]

/* ---------------------------------- 原文段落缓存 ---------------------------------- */

interface Block {
  page_no: number
  kind: string
  text: string
}
const contentCache = reactive(new Map<string, Block[]>())
const contentLoading = reactive(new Set<string>())
const contentFailed = reactive(new Set<string>())

async function ensureContent(documentId: string | null | undefined): Promise<void> {
  if (!documentId || contentCache.has(documentId) || contentLoading.has(documentId)) return
  contentFailed.delete(documentId)
  contentLoading.add(documentId)
  try {
    const data = await documentsApi.content(documentId)
    contentCache.set(documentId, data.blocks ?? [])
    if (mode.value === 'text') refreshLinks()
  } catch {
    contentFailed.add(documentId)
  } finally {
    contentLoading.delete(documentId)
  }
}

interface WindowItem {
  text: string
  hit: boolean
}
const norm = (text: string): string => text.replace(/\s+/g, '').replace(/[，。；：、（）()]/g, '')
function windowAround(documentId: string | null | undefined, quote: string): WindowItem[] {
  const blocks = documentId ? contentCache.get(documentId) : undefined
  if (!blocks || !blocks.length) return [{ text: quote, hit: true }]
  const needle = norm(quote).slice(0, 26)
  let at = -1
  if (needle) {
    at = blocks.findIndex((block) => norm(block.text).includes(needle))
    if (at < 0) {
      const short = needle.slice(0, 12)
      at = blocks.findIndex((block) => norm(block.text).includes(short))
    }
  }
  if (at < 0) return [{ text: quote, hit: true }]
  const start = Math.max(0, at - 3)
  const end = Math.min(blocks.length, at + 4)
  return blocks.slice(start, end).map((block, index) => ({ text: block.text, hit: start + index === at }))
}
function scrollToHit(container: HTMLElement | null): void {
  const hit = container?.querySelector<HTMLElement>('.para.hit')
  hit?.scrollIntoView({ block: 'center' })
}

/** 文本对照的连线：按左右两侧命中段落的实际位置画曲线；滚动、缩放、内容变化后同步重算 */
const linkLines = ref<Array<{ x1: number; y1: number; x2: number; y2: number }>>([])
let linkFrame = 0
let linkObserver: ResizeObserver | null = null
function measureLinks(): void {
  const host = root.value?.querySelector<HTMLElement>('.text-pair')
  if (!host) {
    linkLines.value = []
    return
  }
  const base = host.getBoundingClientRect()
  const panes = [...host.querySelectorAll<HTMLElement>('[data-text-pane]')]
  const hits: HTMLElement[] = []
  for (const pane of panes) {
    const hit = pane.querySelector<HTMLElement>('.para.hit')
    if (hit) hits.push(hit)
  }
  const lines: Array<{ x1: number; y1: number; x2: number; y2: number }> = []
  for (let i = 1; i < hits.length; i += 1) {
    const prev = hits[i - 1]!.getBoundingClientRect()
    const cur = hits[i]!.getBoundingClientRect()
    lines.push({
      x1: Math.max(0, prev.right - base.left),
      y1: prev.top + prev.height / 2 - base.top,
      x2: Math.min(base.width, cur.left - base.left),
      y2: cur.top + cur.height / 2 - base.top,
    })
  }
  linkLines.value = lines
}
function scheduleLinks(): void {
  if (linkFrame) cancelAnimationFrame(linkFrame)
  linkFrame = requestAnimationFrame(() => {
    linkFrame = 0
    measureLinks()
  })
}
function refreshLinks(): void {
  void nextTick(() => {
    window.setTimeout(scheduleLinks, 40)
    window.setTimeout(scheduleLinks, 180)
  })
}
let resizeTimer: number | undefined
function onResize(): void {
  if (resizeTimer) window.clearTimeout(resizeTimer)
  resizeTimer = window.setTimeout(scheduleLinks, 80)
}

/* ---------------------------------- 选择投标人 ---------------------------------- */

const chosen = ref<string[]>([])
const matrixBidder = ref('')
const chosenNames = computed(() => chosen.value.map((id) => bidders.value.find((bidder) => bidder.id === id)?.name ?? id).join('、'))
watch(
  bidders,
  (list) => {
    const valid = new Set(list.map((bidder) => bidder.id))
    const retained = chosen.value.filter((id) => valid.has(id))
    for (const bidder of list) {
      if (retained.length >= 2) break
      if (!retained.includes(bidder.id)) retained.push(bidder.id)
    }
    chosen.value = retained
    if (!matrixBidder.value || !valid.has(matrixBidder.value)) matrixBidder.value = list[0]?.id ?? ''
  },
  { immediate: true },
)
function toggleChosen(id: string, max: number): void {
  const index = chosen.value.indexOf(id)
  if (index >= 0) {
    if (chosen.value.length <= 2) return
    chosen.value = chosen.value.filter((item) => item !== id)
  } else {
    if (chosen.value.length >= max) chosen.value = [...chosen.value.slice(1), id]
    else chosen.value = [...chosen.value, id]
  }
}

/* ---------------------------------- 文本对照 ---------------------------------- */

const compare = ref<CompareResult | null>(null)
const compareLoading = ref(false)
const compareError = ref<unknown>(null)
const pairIndex = ref(0)

const compareKey = computed(() => `${props.projectId}:${props.runId ?? ''}:${chosen.value.join(',')}`)
let compareSequence = 0
let compareActiveKey = ''
let compareLoadedKey = ''

async function loadCompare(): Promise<void> {
  const ids = chosen.value.slice(0, 3)
  const key = compareKey.value
  if (ids.length < 2) {
    compare.value = null
    compareError.value = null
    compareLoading.value = false
    return
  }
  const sequence = ++compareSequence
  compareActiveKey = key
  compareLoading.value = true
  compareError.value = null
  if (compareLoadedKey !== key) compare.value = null
  try {
    const result = await compareApi.run(props.projectId, ids, 40)
    if (sequence !== compareSequence || key !== compareKey.value) return
    compare.value = result
    compareLoadedKey = key
    pairIndex.value = 0
    const first = result.rows[0]
    if (first) {
      void ensureContent(first.a.document_id)
      if (first.b) void ensureContent(first.b.document_id)
      if (first.c) void ensureContent(first.c.document_id)
    }
  } catch (error) {
    if (sequence === compareSequence && key === compareKey.value) compareError.value = error
  } finally {
    if (sequence === compareSequence) {
      compareLoading.value = false
      compareActiveKey = ''
    }
  }
}

const compareBidders = computed(() => compare.value?.bidders ?? [])
const compareRows = computed(() => compare.value?.rows ?? [])
const activeRow = computed(() => compareRows.value[pairIndex.value] ?? null)

const textColumns = computed(() => {
  const row = activeRow.value
  if (!row) return []
  const bidderIds = compareBidders.value.map((bidder) => bidder.id)
  const sides = [row.a, row.b ?? null, row.c ?? null]
  return bidderIds.slice(0, sides.length).map((id, index) => {
    const side = sides[index]
    const bidder = compareBidders.value.find((item) => item.id === id)
    const similarity = row.similarities?.[id] ?? row.similarity
    return {
      id,
      name: bidder?.name ?? id,
      short: bidder ? (shortOf.value[bidder.id] ?? bidder.name) : id,
      side,
      similarity,
      high: similarity >= 0.85,
      window: side ? windowAround(side.document_id, side.text) : [],
    }
  })
})

function selectPair(index: number): void {
  pairIndex.value = index
  const row = compareRows.value[index]
  if (!row) return
  for (const side of [row.a, row.b, row.c]) if (side) void ensureContent(side.document_id)
  void nextTick(() => {
    document.querySelectorAll<HTMLElement>('[data-text-pane]').forEach((el) => scrollToHit(el))
    refreshLinks()
  })
}
watch(pairIndex, (index) => {
  const row = compareRows.value[index]
  if (!row) return
  for (const side of [row.a, row.b, row.c]) if (side) void ensureContent(side.document_id)
  refreshLinks()
})
watch(compareRows, () => refreshLinks())
watch(mode, (next) => { if (next === 'text') refreshLinks() })

/* ---------------------------------- 属性对照 ---------------------------------- */

interface PropRow {
  clue: Clue
  key: string
  left: string
  right: string
  same: boolean
  result: string
}
function parseQuote(quote: string): { key: string; value: string } {
  const marked = quote.includes('·') ? quote.slice(quote.indexOf('·') + 1).trim() : quote.trim()
  const colon = marked.indexOf('：')
  if (colon >= 0) return { key: marked.slice(0, colon).trim(), value: marked.slice(colon + 1).trim() }
  const space = marked.indexOf(' ')
  if (space >= 0) return { key: marked.slice(0, space).trim(), value: marked.slice(space + 1).trim() }
  return { key: marked, value: '' }
}
function prettyValue(value: string): string {
  return value.replace(/(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?(?:\.\d+)?Z?/, '$1 $2')
}
function resultText(clue: Clue, same: boolean): string {
  const diff = clue.title.match(/相差\s*([\d.]+\s*分钟)/)
  if (diff) return `相差 ${diff[1]}`
  const overlap = clue.title.match(/重合度\s*([\d.]+%)/)
  if (overlap) return `重合度 ${overlap[1]}`
  return same ? '相同' : '不同'
}

const propBidders = computed(() => {
  const ids = chosen.value.slice(0, 2)
  return ids.map((id) => {
    const bidder = bidders.value.find((item) => item.id === id)
    return { id, name: bidder?.name ?? id, short: bidder ? (shortOf.value[bidder.id] ?? bidder.name) : id }
  })
})

const propRows = computed<PropRow[]>(() => {
  const [left, right] = propBidders.value
  if (!left || !right) return []
  const clues = analysis.data.value?.groups.flatMap((group) => group.clues) ?? []
  const rows: PropRow[] = []
  for (const clue of clues) {
    const leftEvidence = clue.evidence.find(
      (item) => item.bidder_id === left.id && (item.page_no === 0 || item.kind === 'meta' || item.quote.startsWith('文档属性')),
    )
    const rightEvidence = clue.evidence.find(
      (item) => item.bidder_id === right.id && (item.page_no === 0 || item.kind === 'meta' || item.quote.startsWith('文档属性')),
    )
    if (!leftEvidence || !rightEvidence) continue
    const a = parseQuote(leftEvidence.quote)
    const b = parseQuote(rightEvidence.quote)
    if (!a.key || a.key !== b.key) continue
    const lv = prettyValue(a.value)
    const rv = prettyValue(b.value)
    rows.push({ clue, key: a.key === '上传' ? '上传地址' : a.key, left: lv, right: rv, same: lv === rv, result: resultText(clue, lv === rv) })
  }
  // 同一属性出现多次时只保留第一条（例如上传 IP 与其他上传属性）
  const seen = new Set<string>()
  return rows.filter((row) => {
    const key = `${row.key}|${row.left}|${row.right}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
})
const propIndex = ref(0)
const activeProp = computed(() => propRows.value[propIndex.value] ?? null)
const propSame = computed(() => propRows.value.filter((row) => row.same).length)
const propDiff = computed(() => propRows.value.length - propSame.value)
const propMaxGrade = computed(() => {
  const order = ['重点核查', '疑似异常', '一般关注', '暂无法评级', '未发现异常']
  return [...propRows.value].sort((a, b) => order.indexOf(a.clue.grade) - order.indexOf(b.clue.grade))[0]?.clue.grade ?? null
})

const VERDICT_LABEL: Record<string, string> = { 支持: '支持', 推翻: '削弱', 存疑: '不足以判断' }

/* ---------------------------------- 响应对照 ---------------------------------- */

const matrix = ref<Matrix | null>(null)
const matrixLoading = ref(false)
const matrixError = ref<unknown>(null)
const responseIndex = ref(0)

const matrixKey = computed(() => `${props.projectId}:${matrixBidder.value}`)
let matrixSequence = 0
let matrixActiveKey = ''
let matrixLoadedKey = ''

async function loadMatrix(): Promise<void> {
  const bidderId = matrixBidder.value
  const key = matrixKey.value
  if (!bidderId) {
    matrix.value = null
    matrixError.value = null
    matrixLoading.value = false
    return
  }
  const sequence = ++matrixSequence
  matrixActiveKey = key
  matrixLoading.value = true
  matrixError.value = null
  if (matrixLoadedKey !== key) matrix.value = null
  try {
    const result = await runsApi.matrix(props.projectId, bidderId, 80)
    if (sequence !== matrixSequence || key !== matrixKey.value) return
    matrix.value = result
    matrixLoadedKey = key
    responseIndex.value = 0
    const first = result.rows[0]
    if (first) {
      void ensureContent(first.document_id)
      if (first.match) void ensureContent(first.match.document_id)
    }
  } catch (error) {
    if (sequence === matrixSequence && key === matrixKey.value) matrixError.value = error
  } finally {
    if (sequence === matrixSequence) {
      matrixLoading.value = false
      matrixActiveKey = ''
    }
  }
}

/** 唯一的取数监听：模式或选择变化只触发一次，重复切换不并发打同一请求。 */
watch(
  [mode, compareKey, matrixKey],
  ([nextMode, nextCompareKey, nextMatrixKey]) => {
    if (nextMode === 'text') {
      if (chosen.value.length >= 2 && nextCompareKey !== compareLoadedKey && nextCompareKey !== compareActiveKey) void loadCompare()
    } else if (nextMode === 'response') {
      if (matrixBidder.value && nextMatrixKey !== matrixLoadedKey && nextMatrixKey !== matrixActiveKey) void loadMatrix()
    } else {
      propIndex.value = 0
    }
  },
  { immediate: true },
)

const matrixRows = computed(() => matrix.value?.rows ?? [])
const activeResponse = computed(() => matrixRows.value[responseIndex.value] ?? null)
const VERDICT_TONE: Record<Verdict, string> = {
  满足: 'vc-ok',
  正偏离: 'vc-ok',
  负偏离: 'vc-no',
  未响应: 'vc-no',
  无法判断: 'vc-neutral',
}
const FRAME_TONE: Record<Verdict, string> = {
  满足: 'green',
  正偏离: 'green',
  负偏离: 'high',
  未响应: 'high',
  无法判断: 'amber',
}
const responseWindows = computed(() => {
  const row = activeResponse.value
  if (!row) return { left: [] as WindowItem[], right: [] as WindowItem[] }
  return {
    left: windowAround(row.document_id, row.text),
    right: row.match ? windowAround(row.match.document_id, row.match.text) : [],
  }
})
function selectResponse(index: number): void {
  responseIndex.value = index
  const row = matrixRows.value[index]
  if (!row) return
  void ensureContent(row.document_id)
  if (row.match) void ensureContent(row.match.document_id)
  void nextTick(() => {
    document.querySelectorAll<HTMLElement>('[data-response-pane]').forEach((el) => scrollToHit(el))
  })
}

/* ---------------------------------- 模式切换与全屏 ---------------------------------- */

const root = ref<HTMLElement | null>(null)
const fullscreen = ref(false)
async function toggleFullscreen(): Promise<void> {
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await root.value?.requestFullscreen()
  } catch {
    // 浏览器不允许全屏时保持原样，不假装成功
  }
}
function onFullscreenChange(): void {
  fullscreen.value = Boolean(document.fullscreenElement)
  void nextTick(() => {
    document.querySelectorAll<HTMLElement>('[data-text-pane],[data-response-pane]').forEach((el) => scrollToHit(el))
    refreshLinks()
  })
}
onMounted(() => {
  document.addEventListener('fullscreenchange', onFullscreenChange)
  window.addEventListener('resize', onResize)
  // capture 阶段监听所有面板滚动，滚动条拖动时连线也实时对齐
  window.addEventListener('scroll', scheduleLinks, true)
  if (typeof ResizeObserver !== 'undefined' && root.value) {
    linkObserver = new ResizeObserver(scheduleLinks)
    linkObserver.observe(root.value)
  }
})
onBeforeUnmount(() => {
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  window.removeEventListener('resize', onResize)
  window.removeEventListener('scroll', scheduleLinks, true)
  linkObserver?.disconnect()
  linkObserver = null
  if (resizeTimer) window.clearTimeout(resizeTimer)
  if (linkFrame) cancelAnimationFrame(linkFrame)
})

function switchMode(next: Mode): void {
  if (next === 'props' && chosen.value.length > 2) chosen.value = chosen.value.slice(0, 2)
  mode.value = next
  if (next === 'text') refreshLinks()
}

/* ---------------------------------- 打开原件 ---------------------------------- */
function openDoc(documentId: string, fileName: string, page?: number | null, bbox?: [number, number, number, number] | null, quote?: string): void {
  viewer.show({ documentId, title: fileName, fileName, page: page ?? null, bbox: bbox ?? null, quote: quote ?? null })
}

/* ---------------------------------- 尾部三栏文字 ---------------------------------- */
const textFoot = computed(() => {
  const row = activeRow.value
  if (!row) return null
  const high = compareRows.value.filter((item) => item.similarity >= 0.85).length
  const grade = high ? '重点核查' : '一般关注'
  return {
    title: compareBidders.value.map((bidder) => shortOf.value[bidder.id] ?? bidder.name).join(' × '),
    grade,
    count: compareRows.value.length,
    text: high
      ? `当前 ${compareRows.value.length} 组相近段落中，${high} 组相似度不低于 85%。相似度只说明字面接近，是否属于异常一致要结合是否排除模板与上下文判断。`
      : `当前 ${compareRows.value.length} 组段落相似度均低于 85%，属于部分相似；相似不等于逐字相同，需结合原文判断。`,
  }
})

</script>

<template>
  <div ref="root" class="cmp" :class="fullscreen ? 'is-full' : ''">
    <!-- 两行工具栏：第一行模式与全屏，第二行完整投标人选择 -->
    <nav class="cmp-modes" aria-label="对照工具">
      <div class="cmp-toolbar-row">
        <div class="seg" role="tablist" aria-label="对照类型">
          <button
            v-for="item in MODES"
            :key="item.value"
            type="button"
            role="tab"
            :aria-selected="mode === item.value"
            :class="mode === item.value ? 'on' : ''"
            @click="switchMode(item.value)"
          >
            {{ item.label }}
          </button>
        </div>
        <span v-if="mode === 'text' && compare" class="tail">
          达到相似门槛 <b class="num">{{ compare.total ?? compareRows.length }}</b> 组 · 85% 以上高度相似
        </span>
        <span v-else-if="mode === 'props' && propRows.length" class="tail">{{ propSame }} 项相同 · {{ propDiff }} 项不同</span>
        <span v-else-if="mode === 'response' && matrix" class="tail">展示 <b class="num">{{ matrix.shown }}</b> / {{ matrix.total }} 条要求</span>
        <button type="button" class="full-btn" @click="toggleFullscreen">
          <component :is="fullscreen ? Minimize2 : Expand" :size="15" :stroke-width="1.75" aria-hidden="true" />
          {{ fullscreen ? '退出全屏' : '全屏' }}
        </button>
      </div>

      <div class="cmp-toolbar-row picker-row">
        <span class="lbl">{{ mode === 'response' ? '当前投标人' : mode === 'text' ? '选 2–3 家并排' : '选 2 家对照' }}</span>
        <template v-if="materials.isPending.value">
          <Skeleton class="h-8 w-72 max-w-full" />
        </template>
        <template v-else-if="materials.isError.value">
          <span class="picker-error">投标人名单读取失败</span>
          <button type="button" class="mini-link" @click="materials.refetch()">重试</button>
        </template>
        <span v-else-if="!bidders.length" class="selection-names">还没有投标人，请先在材料页上传投标文件。</span>
        <Select v-else-if="mode === 'response'" v-model="matrixBidder">
          <SelectTrigger class="h-8 w-[360px] max-w-full text-[13px]" aria-label="选择响应对照投标人">
            <SelectValue placeholder="选择一家投标人" />
          </SelectTrigger>
          <SelectContent class="w-[360px] max-w-[calc(100vw-32px)]">
            <SelectItem v-for="bidder in bidders" :key="bidder.id" :value="bidder.id" class="whitespace-normal">
              {{ bidder.name }}
            </SelectItem>
          </SelectContent>
        </Select>
        <DropdownMenu v-else>
          <DropdownMenuTrigger as-child>
            <button type="button" class="bidder-select-trigger" :aria-label="`已选 ${chosen.length} 家投标人，展开修改`">
              已选 {{ chosen.length }} 家投标人
              <ChevronDown :size="14" :stroke-width="1.75" aria-hidden="true" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" class="w-[380px] max-w-[calc(100vw-32px)]">
            <DropdownMenuLabel>{{ mode === 'text' ? '选择 2–3 家，至少保留 2 家' : '选择 2 家，切换新选择会替换最早一家' }}</DropdownMenuLabel>
            <DropdownMenuCheckboxItem
              v-for="bidder in bidders"
              :key="bidder.id"
              :model-value="chosen.includes(bidder.id)"
              class="py-2 leading-[1.5]"
              @update:model-value="toggleChosen(bidder.id, mode === 'text' ? 3 : 2)"
              @select.prevent
            >
              <span class="whitespace-normal break-words">{{ bidder.name }}</span>
            </DropdownMenuCheckboxItem>
          </DropdownMenuContent>
        </DropdownMenu>
        <span v-if="mode !== 'response' && chosenNames" class="selection-names" :title="chosenNames">{{ chosenNames }}</span>
      </div>
    </nav>

    <!-- ============ 文本对照 ============ -->
    <div v-if="mode === 'text'" class="cmp-main has-index">
      <aside class="cmp-index">
        <div class="index-head">
          <div class="ih-top"><b>相近段落</b><span class="num">{{ compareRows.length }} 组</span></div>
          <h2>原文并排对照</h2>
          <p>点条目切换阅读位置；红虚框圈出对应段落，连线标出对齐关系。</p>
        </div>
        <div class="index-tabs">成对段落 <b class="num">{{ compareRows.length }}</b> 组</div>
        <div class="index-list">
          <button
            v-for="(row, index) in compareRows"
            :key="index"
            type="button"
            :class="pairIndex === index ? 'on' : ''"
            @click="selectPair(index)"
          >
            <span class="n num">{{ String(index + 1).padStart(2, '0') }}</span>
            第 {{ index + 1 }} 组
            <span class="sim">{{ Math.round(row.similarity * 100) }}%</span>
          </button>
          <p v-if="!compareRows.length && !compareLoading" class="index-empty">所选投标人之间没有达到相似门槛的段落。</p>
        </div>
      </aside>

      <main class="cmp-body text-pairs">
        <ErrorNotice v-if="compareError" :error="compareError" @retry="loadCompare" />
        <div v-else-if="compareLoading && !compare" class="pane-skeleton"><Skeleton class="h-full w-full" /></div>
        <EmptyState v-else-if="chosen.length < 2" :icon="Columns2" title="选择两家或三家投标人" description="并排对照只列达到相似门槛的段落，需要材料已经解析。" />
        <div v-else-if="activeRow" class="text-pair" :class="textColumns.length > 2 ? 'three' : ''">
          <!-- 连线层 -->
          <svg class="link-layer" aria-hidden="true">
            <path v-for="(line, index) in linkLines" :key="index" :d="`M${line.x1} ${line.y1} C ${line.x1 + 18} ${line.y1}, ${line.x2 - 18} ${line.y2}, ${line.x2} ${line.y2}`" />
            <circle v-for="(line, index) in linkLines" :key="`a${index}`" :cx="line.x1" :cy="line.y1" r="3.5" />
            <circle v-for="(line, index) in linkLines" :key="`b${index}`" :cx="line.x2" :cy="line.y2" r="3.5" />
          </svg>
          <template v-for="(column, index) in textColumns" :key="column.id">
          <div v-if="index > 0" class="pane-connector" aria-hidden="true" />
          <section class="pane" :class="column.side && column.high ? 'high' : ''">
            <header class="pane-h">
              <FileText :size="15" :stroke-width="1.75" aria-hidden="true" />
              <b :title="column.side?.file_name ?? column.name">
                {{ column.side?.file_name ?? column.name }}
              </b>
              <span class="spacer" />
              <span class="pos num">{{ column.side?.page_no ? `第 ${column.side.page_no} 页` : column.side ? '文档属性' : '未匹配' }}</span>
              <span>{{ column.short }}</span>
              <button
                v-if="column.side"
                type="button"
                class="mini-link"
                @click="openDoc(column.side.document_id, column.side.file_name, column.side.page_no, column.side.bbox, column.side.text)"
              >
                查看原文
              </button>
            </header>
            <div class="pane-body" data-text-pane>
              <div v-if="column.window.length" class="sheet">
                <div class="sheet-meta">
                  <span class="sheet-file">{{ column.side?.file_name ?? column.name }}</span>
                  <span>{{ column.side?.page_no ? `原件第 ${column.side.page_no} 页` : '文档属性' }}</span>
                </div>
                <p v-for="(item, index) in column.window" :key="index" class="para" :class="item.hit ? 'hit' : ''">
                  {{ item.text }}
                </p>
                <div class="sheet-foot">{{ column.short }} · {{ column.side?.page_no ? `第 ${column.side.page_no} 页` : '文档属性' }}</div>
              </div>
              <p v-else class="para-missing">这家没有匹配到相近段落</p>
              <p v-if="column.side && contentFailed.has(column.side.document_id)" class="content-warning">
                原文上下文读取失败，当前只显示命中段落。
                <button type="button" class="mini-link" @click="ensureContent(column.side?.document_id)">重试</button>
              </p>
              <div v-if="column.side" class="sim-badge" :class="column.high ? 'high' : ''">
                相似度 <b class="num">{{ Math.round((column.similarity ?? 0) * 100) }}%</b> · {{ column.high ? '高度相似' : '部分相似' }}
              </div>
            </div>
          </section>
          </template>
        </div>
        <EmptyState
          v-else
          :icon="Columns2"
          :title="chosen.length < 2 ? '选择两家或三家投标人' : '没有可对照的相近段落'"
          :description="chosen.length < 2 ? '并排对照只列达到相似门槛的段落；需要原始材料已经解析。' : '当前投标人之间没有达到相似门槛的段落，可更换投标人再试。'"
        />
      </main>
    </div>

    <!-- ============ 属性对照 ============ -->
    <div v-else-if="mode === 'props'" class="cmp-main has-index">
      <aside class="cmp-index">
        <div class="index-head">
          <div class="ih-top"><b>属性项</b><GradePill v-if="propMaxGrade" :grade="propMaxGrade" /></div>
          <h2>文件自身的制作痕迹</h2>
          <p>读取两份投标文件的元数据，逐项并排，不修改原件。</p>
        </div>
        <div class="index-tabs">{{ propRows.length }} 项属性</div>
        <div class="index-list">
          <button
            v-for="(row, index) in propRows"
            :key="index"
            type="button"
            :class="propIndex === index ? 'on' : ''"
            @click="propIndex = index"
          >
            <span class="n num">{{ String(index + 1).padStart(2, '0') }}</span>
            {{ row.key }}
          </button>
          <p v-if="!propRows.length" class="index-empty">没有可对照的文档属性；需要两家投标文件及已完成的投标文件分析。</p>
        </div>
      </aside>
      <main class="cmp-body one">
        <ErrorNotice v-if="analysis.isError.value" :error="analysis.error.value" @retry="analysis.refetch()" />
        <div v-else-if="analysis.isPending.value" class="pane-skeleton" aria-hidden="true"><Skeleton class="h-full w-full" /></div>
        <EmptyState v-else-if="chosen.length < 2" :icon="Columns2" title="选择两家投标人" description="属性对照需要两家投标文件及已完成的投标文件分析。" />
        <EmptyState v-else-if="!propRows.length" :icon="Columns2" title="没有可对照的文档属性" description="当前两家投标文件没有可配对的属性记录，可更换投标人或先完成分析。" />
        <template v-else>
        <div class="props">
          <div class="props-h">
            <b>两份投标文件自身的属性</b>
            <span>读的是文件元数据，不改原件</span>
          </div>
          <table>
            <colgroup>
              <col style="width: 150px" />
              <col />
              <col />
              <col style="width: 190px" />
              <col style="width: 96px" />
            </colgroup>
            <thead>
              <tr>
                <th>属性</th>
                <th>{{ propBidders[0]?.name ?? '投标文件 A' }}</th>
                <th>{{ propBidders[1]?.name ?? '投标文件 B' }}</th>
                <th>对照结果</th>
                <th>线索</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, index) in propRows"
                :key="index"
                :class="propIndex === index ? 'on' : ''"
                @click="propIndex = index"
              >
                <td class="k">{{ row.key }}</td>
                <td :class="row.same ? 'same' : 'different'">{{ row.left }}</td>
                <td :class="row.same ? 'same' : 'different'">{{ row.right }}</td>
                <td class="res" :class="row.same ? '' : 'muted'">
                  <b>{{ row.same ? '相同' : row.result }}</b>
                  <span v-if="row.clue.title.includes('与投标人名称不符')" class="mut">不是{{ short(propBidders[0]?.name ?? '') }}的名称</span>
                </td>
                <td><span class="clue-link">线索 {{ row.clue.rule_id }}</span></td>
              </tr>
            </tbody>
          </table>
          <div class="props-f">
            <span v-for="bidder in propBidders" :key="bidder.id"><FileText :size="13" :stroke-width="1.75" aria-hidden="true" />{{ bidder.name }}</span>
          </div>
        </div>
        <div class="why">
          <div class="why-i">
            <b>作者与公司</b>
            <p>文档属性里记着编制人所属的单位。两家投标文件的作者、公司写成同一家，说明文件可能在同一处制作。</p>
          </div>
          <div class="why-i">
            <b>创建时间</b>
            <p>两份文件的生成时间只差几分钟，编辑会话又完全重合，不像各自独立编制。</p>
          </div>
          <div class="why-i">
            <b>制作环境</b>
            <p>制作机器码、加密锁号、上传地址相同，通常意味着同一台电脑、同一把计价锁、同一个网络出口。</p>
          </div>
        </div>
        </template>
      </main>
    </div>

    <!-- ============ 响应对照 ============ -->
    <template v-else>
      <div v-if="matrixLoading && !matrix" class="cmp-main response-loading">
        <div class="pane-skeleton"><Skeleton class="h-full w-full" /></div>
      </div>
      <div v-else-if="matrixError" class="cmp-main response-loading">
        <ErrorNotice :error="matrixError" @retry="loadMatrix" />
      </div>
      <div v-else-if="matrix" class="cmp-main response-main">
        <aside class="req">
          <header class="pane-h">
            <b>招标文件里的要求</b>
            <span class="spacer" />
            <span>从 {{ matrix.total }} 条中展示 {{ matrix.shown }} 条</span>
          </header>
          <ul>
            <li
              v-for="(row, index) in matrixRows"
              :key="index"
              :class="responseIndex === index ? 'on' : ''"
            >
              <button type="button" :aria-pressed="responseIndex === index" @click="selectResponse(index)">
                <span class="k">{{ row.kind }}</span>
                <span class="t">{{ row.text }}</span>
                <span class="verdict-chip" :class="VERDICT_TONE[row.verdict]">{{ row.verdict }}</span>
              </button>
            </li>
            <li v-if="!matrixRows.length" class="req-empty">没有可对照的招标要求。</li>
          </ul>
        </aside>
        <div class="response-panes">
          <div v-if="activeResponse" class="response-pair">
            <section class="pane">
              <header class="pane-h">
                <FileText :size="15" :stroke-width="1.75" aria-hidden="true" />
                <b>{{ activeResponse.file_name }}</b>
                <span class="spacer" />
                <span class="pos num">{{ activeResponse.page_no ? `第 ${activeResponse.page_no} 页` : '原文' }}</span>
                <span>招标文件</span>
                <button type="button" class="mini-link" @click="openDoc(activeResponse.document_id, activeResponse.file_name, activeResponse.page_no, activeResponse.bbox, activeResponse.text)">查看原文</button>
              </header>
              <div class="pane-body" data-response-pane>
                <div class="sheet">
                  <p v-for="(item, index) in responseWindows.left" :key="index" class="para" :class="item.hit ? 'hit navy' : ''">{{ item.text }}</p>
                </div>
              </div>
            </section>
            <div class="connector" aria-hidden="true">
              <span class="verdict-chip" :class="VERDICT_TONE[activeResponse.verdict]">{{ activeResponse.verdict }}</span>
            </div>
            <section class="pane" :class="FRAME_TONE[activeResponse.verdict]">
              <header class="pane-h">
                <FileText :size="15" :stroke-width="1.75" aria-hidden="true" />
                <b>{{ activeResponse.match?.file_name ?? `投标响应（${matrix.bidder.name}）` }}</b>
                <span class="spacer" />
                <span v-if="activeResponse.match" class="pos num">{{ activeResponse.match.page_no ? `第 ${activeResponse.match.page_no} 页` : '原文' }}</span>
                <span>{{ short(matrix.bidder.name) }}</span>
                <button
                  v-if="activeResponse.match"
                  type="button"
                  class="mini-link"
                  @click="openDoc(activeResponse.match.document_id, activeResponse.match.file_name, activeResponse.match.page_no, activeResponse.match.bbox, activeResponse.match.text)"
                >
                  查看原文
                </button>
              </header>
              <div class="pane-body" data-response-pane>
                <div v-if="responseWindows.right.length" class="sheet">
                  <p
                    v-for="(item, index) in responseWindows.right"
                    :key="index"
                    class="para"
                    :class="item.hit ? `hit ${FRAME_TONE[activeResponse.verdict]}` : ''"
                  >
                    {{ item.text }}
                  </p>
                </div>
                <p v-else class="para-missing">系统未识别到对应响应内容，请结合投标原件复核。</p>
              </div>
            </section>
          </div>
          <EmptyState
            v-else
            :icon="Scale"
            :title="matrixBidder ? '没有可对照的招标要求' : '选一家投标人开始对照'"
            :description="matrixBidder ? '当前材料没有提取到可对照的要求，可更换投标人或查看招标文件分析结果。' : '没有投标人时，先在材料页上传投标文件。'"
          />
        </div>
      </div>
      <EmptyState v-else :icon="Scale" title="选一家投标人开始对照" description="没有投标人时，先在材料页上传投标文件。" />
    </template>

    <!-- 底部三栏：事实 / 说明 / 下一步 -->
    <footer class="cmp-foot">
      <template v-if="mode === 'text' && textFoot">
        <div class="cf">
          <div class="lbl">事实</div>
          <p>{{ textFoot.text }}</p>
        </div>
        <div class="cf">
          <div class="lbl">怎么比对的</div>
          <p>把各家投标文件的段落两两比对，排除招标文件里的模板段落；相似度不低于 85% 标高度相似，60%–85% 标部分相似。只做字面比对，不调模型。</p>
        </div>
        <div class="cf">
          <div class="lbl">下一步</div>
          <p>相似不等于逐字相同，也不等于串通；应回到原件，结合是否共用模板、同一制作环境等情况由人工复核写入报告。</p>
          <button type="button" class="mini-link" @click="router.push(`/projects/${props.projectId}/report#review`)">查看复核记录</button>
        </div>
      </template>
      <template v-else-if="mode === 'props'">
        <div class="cf">
          <div class="lbl">事实</div>
          <p v-if="propRows.length">
            {{ propRows.length }} 项文档属性里，{{ propSame }} 项完全相同，{{ propDiff }} 项不同；对照结果按原始属性值判断。
          </p>
          <p v-else>还没有可对照的属性数据。</p>
        </div>
        <div class="cf">
          <div class="lbl">当前属性的模型意见</div>
          <template v-if="activeProp">
            <span v-if="activeProp.clue.model_opinion" class="opinion-chip">
              {{ VERDICT_LABEL[activeProp.clue.model_opinion] ?? activeProp.clue.model_opinion }}
              {{ activeProp.clue.model_confidence != null ? activeProp.clue.model_confidence : '' }}
            </span>
            <span v-else class="mut">本次没有模型意见</span>
            <p>{{ activeProp.clue.model_reason ?? activeProp.clue.reason ?? activeProp.clue.fact }}</p>
          </template>
          <p v-else>选择左侧一项属性查看对应的模型意见。</p>
        </div>
        <div class="cf">
          <div class="lbl">当前属性的下一步核实</div>
          <template v-if="activeProp">
            <p>{{ activeProp.clue.suggestion || activeProp.clue.next_step || '结合原件核实这一项属性。' }}</p>
            <p class="note">此处只读原件与依据。人工复核需填写理由并由有权限的人员在项目分析中提交，复核人、时间和历史记录随后写入报告。</p>
            <button type="button" class="mini-link" @click="router.push(`/projects/${props.projectId}/report#review`)">查看复核记录</button>
          </template>
          <p v-else>选择左侧一项属性查看核实建议。</p>
        </div>
      </template>
      <template v-else>
        <div class="cf">
          <div class="lbl">系统的判定</div>
          <template v-if="activeResponse">
            <p><span class="verdict-chip" :class="VERDICT_TONE[activeResponse.verdict]">{{ activeResponse.verdict }}</span> <span class="ml">{{ activeResponse.note || '按招标要求与投标响应原文比对得出。' }}</span></p>
          </template>
          <p v-else>选择左侧一条要求查看判定。</p>
        </div>
        <div class="cf">
          <div class="lbl">系统是怎么对的</div>
          <p>逐条提取带标记、义务词或数值的要求，到这家投标人的文件里找主题最相近的段落，再核对数值。只做字面比对，不调模型；原始“未响应”状态仅表示没有识别到对应段落，需回到原件复核。</p>
        </div>
        <div class="cf">
          <div class="lbl">人工复核说明</div>
          <p v-if="matrix">
            当前展示 {{ matrix.shown }} / {{ matrix.total }} 条要求，上限 {{ matrix.limit }} 条。
            {{ matrix.errors.length ? `解析失败 ${matrix.errors.length} 条，需要处理。` : '当前没有解析失败记录。' }}
          </p>
          <p class="note">此处只读原件与依据。人工复核需填写理由并由有权限的人员在项目分析中提交，复核人、时间和历史记录随后写入报告。</p>
          <button type="button" class="mini-link" @click="router.push(`/projects/${props.projectId}/report#review`)">查看复核记录</button>
        </div>
      </template>
    </footer>
  </div>
</template>

<script lang="ts">
export default { name: 'CompareView' }
</script>

<style scoped>
.cmp {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  height: calc(100dvh - 140px);
  min-height: 640px;
  overflow: hidden;
  background: #f5f6f8;
  border: 1px solid #dfe4ec;
  border-radius: 10px;
}
.cmp:fullscreen,
.cmp.is-full {
  width: 100vw;
  height: 100vh;
  border: 0;
  border-radius: 0;
}
.full-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border: 0;
  border-radius: 6px;
  border: 1px solid var(--line-strong);
  background: var(--card);
  color: var(--foreground);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
}
.full-btn:hover {
  background: var(--muted);
  border-color: var(--primary);
  color: var(--primary);
}
.cmp-modes {
  min-width: 0;
  border-bottom: 1px solid var(--border);
  background: var(--card);
}
.cmp-toolbar-row {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  min-height: 48px;
  padding: 7px 14px;
}
.cmp-toolbar-row + .cmp-toolbar-row {
  border-top: 1px solid var(--border);
}
.cmp-toolbar-row .full-btn {
  flex: none;
}
.cmp-toolbar-row .tail + .full-btn,
.cmp-toolbar-row .seg + .full-btn {
  margin-left: 0;
}
.cmp-toolbar-row .full-btn:first-child,
.cmp-toolbar-row .seg + .full-btn {
  margin-left: auto;
}
.picker-row {
  min-height: 44px;
  padding-top: 5px;
  padding-bottom: 5px;
}
.seg {
  display: inline-flex;
  padding: 3px;
  border-radius: 6px;
  background: #eff2f6;
}
.seg button {
  height: 29px;
  padding: 0 12px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #465365;
  font-size: 13px;
  white-space: nowrap;
  cursor: pointer;
}
.seg button.on {
  background: #fff;
  color: var(--primary);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(23, 32, 46, 0.1);
}
.cmp-modes .lbl {
  margin-left: 4px;
  color: #667386;
  font-size: 12px;
  white-space: nowrap;
}
.bidder-select-trigger {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-width: 164px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--input);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--foreground);
  font-size: 13px;
}
.bidder-select-trigger:hover {
  border-color: var(--primary);
}
.selection-names {
  min-width: 0;
  flex: 1;
  color: var(--muted-foreground);
  font-size: 12px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.picker-error {
  color: var(--destructive);
  font-size: 12px;
}
.cmp-modes .tail {
  display: block;
  min-width: 0;
  margin-left: auto;
  overflow: hidden;
  color: var(--muted-foreground);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cmp-modes .tail b.num {
  color: #17202e;
}
.cmp-main {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-height: 0;
}
.cmp-main.has-index {
  grid-template-columns: 224px minmax(0, 1fr);
}
.response-main {
  grid-template-columns: 300px minmax(0, 1fr);
}
.response-loading {
  padding: 14px;
}
.pane-skeleton {
  height: 100%;
  min-height: 300px;
}
.cmp-index {
  display: flex;
  min-height: 0;
  flex-direction: column;
  border-right: 1px solid #e2e6eb;
  background: #fff;
}
.index-head {
  padding: 16px 16px 14px;
  border-bottom: 1px solid #e6e9ee;
}
.ih-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: #465365;
}
.ih-top b {
  font-size: 14px;
  font-weight: 600;
}
.ih-top .num {
  color: #667386;
}
.index-head h2 {
  margin-top: 8px;
  color: #17202e;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
}
.index-head p {
  margin-top: 6px;
  color: #667386;
  font-size: 12px;
  line-height: 1.65;
}
.index-tabs {
  padding: 11px 16px 8px;
  color: #667386;
  font-size: 12px;
}
.index-list {
  flex: 1;
  overflow-y: auto;
  padding-bottom: 10px;
}
.index-list button {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 38px;
  padding: 8px 16px;
  border: 0;
  background: transparent;
  color: #465365;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}
.index-list button:hover {
  background: #f6f8fb;
}
.index-list button.on {
  background: #edf1fd;
  color: #17202e;
  font-weight: 500;
}
.index-list .n {
  color: var(--muted-foreground);
  font-size: 12px;
}
.index-list button .sim {
  margin-left: auto;
  color: #667386;
  font-size: 12px;
}
.index-empty {
  padding: 12px 16px;
  color: #667386;
  font-size: 12px;
  line-height: 1.65;
}
.cmp-body {
  position: relative;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
.cmp-body.text-pairs {
  padding: 14px;
}
.cmp-body.one {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 18px;
  overflow: auto;
}
.text-pair {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 40px minmax(0, 1fr);
  gap: 0;
  height: 100%;
  min-height: 0;
}
.text-pair.three {
  grid-template-columns: minmax(0, 1fr) 28px minmax(0, 1fr) 28px minmax(0, 1fr);
}
.pane-connector {
  min-width: 0;
}
.link-layer {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 3;
}
.link-layer path {
  fill: none;
  stroke: #c53a2c;
  stroke-width: 1.8;
  stroke-opacity: 0.75;
}
.link-layer circle {
  fill: #fff;
  stroke: #c53a2c;
  stroke-width: 1.8;
}
.pane {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #cbd2dc;
  background: #fff;
}
.pane-h {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 46px;
  flex: none;
  padding: 0 12px;
  border-bottom: 1px solid #e2e6eb;
  color: #667386;
  font-size: 12px;
}
.pane-h :deep(svg) {
  color: var(--primary);
  flex: none;
}
.pane-h b {
  min-width: 0;
  overflow: hidden;
  color: #17202e;
  font-size: 12px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pane-h > span {
  flex: none;
  white-space: nowrap;
}
.pane-h .pos {
  color: #667386;
}
.pane-body {
  position: relative;
  flex: 1;
  overflow: auto;
  padding: 18px 22px 22px;
  background: #eceff3;
}
.sheet {
  min-height: 100%;
  padding: 28px 34px 22px;
  background: #fff;
  border: 1px solid #d9dfe7;
  box-shadow: 0 6px 20px rgba(23, 32, 46, 0.08);
}
.sheet-meta {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 20px;
  padding-bottom: 10px;
  border-bottom: 1px solid #e6e9ee;
  color: #7a8697;
  font-size: 11px;
}
.sheet-file {
  min-width: 0;
  overflow: hidden;
  color: #465365;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sheet-foot {
  margin-top: 22px;
  padding-top: 10px;
  border-top: 1px solid #eef1f5;
  color: #96a1b1;
  font-size: 11px;
  text-align: center;
}
.para {
  margin: 0 0 12px;
  padding: 4px 8px;
  border-radius: 4px;
  color: #273449;
  font-size: 14px;
  line-height: 2;
  text-align: justify;
}
.para.hit {
  border: 2px solid #c53a2c;
  background: #fdf3f1;
  color: #17202e;
  box-shadow: 0 0 0 3px rgba(197, 58, 44, 0.08);
}
.para.hit.navy {
  border-color: var(--primary);
  background: #eef3fd;
}
.para.hit.green {
  border-style: solid;
  border-color: var(--tone-ok-solid);
  background: var(--tone-ok-bg);
}
.para.hit.amber {
  border-style: solid;
  border-color: var(--tone-suspect-border);
  background: var(--tone-suspect-bg);
}
.para.hit.high {
  border-style: solid;
  border-color: var(--tone-high-solid);
  background: var(--tone-high-bg);
}
.para-missing {
  padding: 14px;
  color: var(--muted-foreground);
  font-size: 13px;
}
.content-warning {
  margin-top: 10px;
  color: var(--destructive);
  font-size: 12px;
  line-height: 1.6;
}
.content-warning .mini-link {
  margin-left: 6px;
}
.sim-badge {
  display: flex;
  width: fit-content;
  align-items: center;
  gap: 4px;
  margin-top: 12px;
  padding: 4px 10px;
  border: 1px solid #d5dbe4;
  border-radius: 4px;
  background: #fff;
  color: #465365;
  font-size: 12px;
}
.sim-badge.high {
  border-color: var(--tone-high-border);
  background: var(--tone-high-bg);
  color: var(--tone-high);
}
.mini-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--primary);
  font-size: 12px;
  cursor: pointer;
  white-space: nowrap;
}
.mini-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}
.props {
  flex: 1;
  background: #fff;
  border: 1px solid #cbd2dc;
}
.props-h {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 15px 18px;
  border-bottom: 1px solid #e2e6eb;
}
.props-h b {
  font-size: 15px;
  font-weight: 600;
}
.props-h span {
  color: #667386;
  font-size: 12px;
}
.props table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
}
.props th {
  padding: 10px 14px;
  background: #f7f8fa;
  color: #667386;
  font-size: 12px;
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}
.props td {
  padding: 13px 14px;
  border-top: 1px solid #e2e6eb;
  color: #17202e;
  font-size: 13px;
  vertical-align: middle;
  overflow-wrap: anywhere;
}
.props tbody tr {
  cursor: pointer;
}
.props tbody tr:hover {
  background: #f8fafd;
}
.props tbody tr.on {
  background: #edf1fd;
}
.props td.k {
  color: #465365;
  white-space: nowrap;
}
.props td.different {
  background: #f7f9fc;
}
.props td.res {
  white-space: nowrap;
}
.props td.res .mut {
  margin-left: 6px;
  color: #667386;
  font-size: 12px;
  font-weight: 400;
}
.props td.res.muted {
  color: #465365;
}
.clue-link {
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
}
.props-f {
  display: flex;
  flex-wrap: wrap;
  gap: 28px;
  padding: 11px 16px;
  border-top: 1px solid #e2e6eb;
  color: #667386;
  font-size: 12px;
}
.props-f span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.why {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-top: 18px;
  border: 1px solid #e2e6eb;
  background: #fff;
}
.why-i {
  padding: 15px 18px;
}
.why-i + .why-i {
  border-left: 1px solid #e2e6eb;
}
.why-i b {
  font-size: 13px;
  font-weight: 600;
}
.why-i p {
  margin-top: 5px;
  color: #465365;
  font-size: 12px;
  line-height: 1.65;
}
/* 响应对照 */
.req {
  display: flex;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
  border-right: 1px solid #cbd2dc;
  background: #fff;
}
.req ul {
  flex: 1;
  overflow-y: auto;
}
.req li {
  border-top: 1px solid #e6e9ee;
}
.req li > button {
  display: grid;
  grid-template-columns: 58px minmax(0, 1fr) auto;
  gap: 7px;
  align-items: center;
  width: 100%;
  padding: 10px;
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.req li.on > button {
  background: #edf1fd;
}
.req .k {
  overflow: hidden;
  color: #667386;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.req .t {
  overflow: hidden;
  color: #465365;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.req li.on .t {
  color: #17202e;
  font-weight: 500;
}
.req-empty {
  padding: 16px;
  color: #667386;
  font-size: 12px;
}
.verdict-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 23px;
  padding: 0 8px;
  border-radius: 4px;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
}
.verdict-chip.vc-ok {
  background: #eaf7f0;
  color: #0a7950;
}
.verdict-chip.vc-no {
  background: #fdf2f1;
  color: #b02a23;
}
.verdict-chip.vc-neutral {
  background: #fdf6e9;
  color: #a05a05;
}
.response-panes {
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  padding: 14px;
  background: #f5f6f8;
}
.response-pair {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 44px minmax(0, 1fr);
  height: 100%;
  min-height: 0;
}
.connector {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
}
.connector::before {
  content: '';
  position: absolute;
  top: 50%;
  right: 0;
  left: 0;
  height: 1.5px;
  background: var(--primary);
  opacity: 0.65;
}
.connector .verdict-chip {
  position: relative;
  z-index: 1;
  height: 22px;
  padding: 0 5px;
  font-size: 12px;
}
/* 底部三栏 */
.cmp-foot {
  display: grid;
  grid-template-columns: 1fr 1.15fr 1.15fr;
  border-top: 1px solid #cbd2dc;
  background: #fff;
}
.cf {
  min-width: 0;
  padding: 14px 20px 15px;
}
.cf + .cf {
  border-left: 1px solid #e2e6eb;
}
.cf .lbl {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 5px;
  color: #667386;
  font-size: 12px;
}
.cf p {
  color: #17202e;
  font-size: 13px;
  line-height: 1.65;
}
.cf p.note {
  margin-top: 6px;
  color: #667386;
  font-size: 12px;
}
.cf .mini-link {
  margin-top: 6px;
}
.cf .ml {
  margin-left: 6px;
}
.opinion-chip {
  display: inline-block;
  padding: 1px 7px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--primary-soft);
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
}
.cf .mut {
  color: #667386;
  font-size: 12px;
}
@media (max-width: 1100px) {
  .cmp {
    height: auto;
    min-height: 0;
  }
  .cmp-main.has-index,
  .response-main {
    grid-template-columns: 1fr;
  }
  .cmp-index,
  .req {
    max-height: 220px;
    border-right: 0;
    border-bottom: 1px solid #e2e6eb;
  }
  .text-pair,
  .text-pair.three,
  .response-pair {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .link-layer,
  .connector {
    display: none;
  }
  .pane {
    height: 340px;
  }
  .cmp-foot {
    grid-template-columns: 1fr;
  }
  .cf + .cf {
    border-top: 1px solid #e2e6eb;
    border-left: 0;
  }
  .cmp-toolbar-row {
    gap: 8px;
    padding-right: 10px;
    padding-left: 10px;
  }
  .cmp-toolbar-row .tail {
    display: none;
  }
  .cmp-toolbar-row .full-btn {
    margin-left: auto;
  }
  .selection-names {
    min-width: 140px;
  }
}
</style>
