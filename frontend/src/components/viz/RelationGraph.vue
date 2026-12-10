<script setup lang="ts">
/**
 * 关系图谱，画在示波屏上。
 * 投标人排在外圈，按关联排得相邻；人员、报价、历史项目挂在它连着的两家投标人之间。
 * 节点四类形状不同；连线按线索等级定粗细、按特征定颜色；边上标出线索数，点边跳到证据。
 * reveal 控制点亮的比例：分析进行时从 0 走到 1，节点逐个出现、连线依次画出。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { gradeWeight } from '@/lib/grades'
import { shortNames } from '@/lib/names'
import type { RelationGraph, RelationGraphEdge, RelationGraphNode } from '@/lib/types/analysis'

const props = withDefaults(
  defineProps<{
    graph: RelationGraph
    /** 顶部给状态插槽留出的高度（像素） */
    topInset?: number
    /** 点亮的比例，0 到 1 */
    reveal?: number
    /** 悬停联动的节点 */
    focus?: string | null
    height?: number
    /** 小图：只留节点与连线 */
    compact?: boolean
    /** 分析进行中：连线流动 */
    active?: boolean
    /** 进入时播放完整入场：扫描光掠过、节点依次弹出、连线逐条画出 */
    enter?: boolean
  }>(),
  { reveal: 1, focus: null, height: 380, compact: false, active: false, topInset: 0, enter: false },
)

const emit = defineEmits<{ node: [node: RelationGraphNode]; edge: [edge: RelationGraphEdge] }>()

const host = ref<HTMLElement | null>(null)
const width = ref(640)
const hover = ref<string | null>(null)

let observer: ResizeObserver | null = null
onMounted(() => {
  observer = new ResizeObserver((entries) => {
    width.value = Math.max(280, Math.floor(entries[0]?.contentRect.width ?? 640))
  })
  if (host.value) observer.observe(host.value)
})
onBeforeUnmount(() => observer?.disconnect())

/* ---------------- 布局 ---------------- */

const KIND_NAME: Record<string, string> = { person: '人员', phone: '电话', price: '报价', history: '历史项目', bidder: '投标人' }
const NODE_TONE: Record<string, string> = { high: 'var(--scope-high)', suspect: 'var(--scope-suspect)', watch: 'var(--scope-watch)', ok: 'var(--scope-ok)', pending: 'var(--scope-pending)' }
const toneOf = (grade: string | null | undefined): string => {
  switch (grade) {
    case '重点核查':
      return NODE_TONE.high!
    case '疑似异常':
      return NODE_TONE.suspect!
    case '一般关注':
      return NODE_TONE.watch!
    case '未发现异常':
      return NODE_TONE.ok!
    default:
      return NODE_TONE.pending!
  }
}

interface Placed {
  node: RelationGraphNode
  x: number
  y: number
  /** 投标人在外圈的角度 */
  angle: number
}

const layout = computed(() => {
  const w = width.value
  const h = props.compact ? Math.min(props.height, 150) : props.height
  const cx = w / 2
  // 底部留给图例，外圈整体上移一点，免得投标人名字压在图上
  const legend = props.compact ? 0 : 58
  const inset = props.compact ? 0 : props.topInset
  const cy = (h - legend + inset) / 2
  // 外圈是椭圆而不是正圆：面板通常又宽又扁，正圆只能占中间一窄条，两侧全空着。
  // 横向最多放到画布宽度的 38%（再留出两侧名字的位置），纵向按可用高度的 34%（上方要留两行字）。
  const ry = (h - legend - inset) * 0.34
  const rx = Math.min(w * 0.38, ry * 4.2)
  const bidders = props.graph.nodes.filter((node) => node.kind === 'bidder')
  const hubs = props.graph.nodes.filter((node) => node.kind !== 'bidder')
  const byId = new Map(props.graph.nodes.map((node) => [node.id, node]))

  // 外圈顺序：按关联条数从多到少依次排开，再整圈旋转，让关联最多的那家落在正上方。
  // 不再把有关联的几家串成一串——投标人少的时候那样会全挤在圆的半边，另一半空着。
  const neighbours = new Map<string, Set<string>>()
  for (const edge of props.graph.edges) {
    const a = byId.get(edge.source)
    const b = byId.get(edge.target)
    if (a?.kind === 'bidder' && b?.kind === 'bidder') {
      if (!neighbours.has(a.id)) neighbours.set(a.id, new Set())
      if (!neighbours.has(b.id)) neighbours.set(b.id, new Set())
      neighbours.get(a.id)!.add(b.id)
      neighbours.get(b.id)!.add(a.id)
    }
  }
  const degree = (id: string) => neighbours.get(id)?.size ?? 0
  const ordered: RelationGraphNode[] = [...bidders].sort((x, y) => degree(y.id) - degree(x.id))

  const placed: Placed[] = ordered.map((node, index) => {
    const angle = -Math.PI / 2 + (index * Math.PI * 2) / Math.max(ordered.length, 1)
    return { node, x: cx + rx * Math.cos(angle), y: cy + ry * Math.sin(angle), angle }
  })
  const pos = new Map(placed.map((item) => [item.node.id, item]))

  // 中间节点（人员、报价、历史项目）挂在它连着的投标人之间的弦上：
  // 先取所连投标人的重心，再沿“重心→圆心”方向往回收一点，然后同一处的一串节点沿弦的垂线排开。
  // 这样它们不会全挤在圆心，也不会互相压住；连线短，读者一眼看得出这根证据属于哪两家。
  interface Anchor {
    node: RelationGraphNode
    x: number
    y: number
    angle: number
  }
  const anchors: Anchor[] = []
  for (const hub of hubs) {
    const linked = props.graph.edges
      .filter((edge) => edge.source === hub.id || edge.target === hub.id)
      .map((edge) => (edge.source === hub.id ? edge.target : edge.source))
      .map((id) => pos.get(id))
      .filter((item): item is Placed => Boolean(item) && item!.node.kind === 'bidder')
    if (!linked.length) {
      anchors.push({ node: hub, x: cx, y: cy, angle: 0 })
      continue
    }
    const mx = linked.reduce((sum, item) => sum + item.x, 0) / linked.length
    const my = linked.reduce((sum, item) => sum + item.y, 0) / linked.length
    // 从重心往圆心收 22%：贴在弦的内侧，不压外圈投标人
    const pull = linked.length > 1 ? 0.22 : 0.34
    const x = mx + (cx - mx) * pull
    const y = my + (cy - my) * pull
    anchors.push({ node: hub, x, y, angle: Math.atan2(y - cy, x - cx) })
  }

  // 同一处（相距不到 34 像素）的中间节点归成一组，沿垂直于“圆心→该点”的方向排开
  const clusters: Anchor[][] = []
  for (const anchor of anchors) {
    const hit = clusters.find((cluster) => Math.hypot(cluster[0]!.x - anchor.x, cluster[0]!.y - anchor.y) < 34)
    if (hit) hit.push(anchor)
    else clusters.push([anchor])
  }
  const SPACING = props.compact ? 9 : 26
  for (const cluster of clusters) {
    const first = cluster[0]!
    // 垂线方向：把“圆心→锚点”的方向转 90 度
    const ux = first.x - cx
    const uy = first.y - cy
    const length = Math.hypot(ux, uy) || 1
    const px = -uy / length
    const py = ux / length
    cluster.forEach((anchor, index) => {
      const offset = (index - (cluster.length - 1) / 2) * SPACING
      const x = Math.min(Math.max(anchor.x + px * offset, 18), w - 18)
      const y = Math.min(Math.max(anchor.y + py * offset, 24), h - legend - 8)
      pos.set(anchor.node.id, { node: anchor.node, x, y, angle: anchor.angle })
    })
  }

  // 中间节点（人员、报价、历史项目）在静止时只画形状：它们的名字放进屏底的图例，
  // 悬停图例或节点时再在节点旁显示。这样十来个节点也不会互相压字
  const hubGroupsByKind = new Map<string, RelationGraphNode[]>()
  for (const item of pos.values()) {
    if (item.node.kind === 'bidder') continue
    if (!hubGroupsByKind.has(item.node.kind)) hubGroupsByKind.set(item.node.kind, [])
    hubGroupsByKind.get(item.node.kind)!.push(item.node)
  }
  const hubLegend = [...hubGroupsByKind.entries()].map(([kind, nodes]) => ({ kind, nodes }))

  return { w, h, cx, cy, nodes: [...pos.values()], names: shortNames(bidders.map((node) => ({ id: node.id, label: node.label }))), hubLegend }
})

const nodeAt = (id: string) => layout.value.nodes.find((item) => item.node.id === id)

/** 连线：两头都是投标人且在外圈上不相邻时，向圆心方向弯一点，免得压在中间节点上 */
const pathOf = (edge: RelationGraphEdge): string => {
  const a = nodeAt(edge.source)
  const b = nodeAt(edge.target)
  if (!a || !b) return ''
  const { cx, cy } = layout.value
  const bothBidders = a.node.kind === 'bidder' && b.node.kind === 'bidder'
  const separated = Math.abs(((a.angle - b.angle) % (Math.PI * 2))) > (Math.PI * 2) / 3
  if (!bothBidders || !separated) return `M${a.x} ${a.y}L${b.x} ${b.y}`
  const mx = (a.x + b.x) / 2
  const my = (a.y + b.y) / 2
  const dx = cx - mx
  const dy = cy - my
  const length = Math.hypot(dx, dy) || 1
  return `M${a.x} ${a.y}Q${mx + (dx / length) * 60} ${my + (dy / length) * 60} ${b.x} ${b.y}`
}

/**
 * 连线计数标签的位置：同一条弧线的中点会重合（同一对投标人之间每类特征一条线，中点完全一样），
 * 三条线叠在一起就只剩一个数字。这里把落在同一处的标签沿垂直方向错开，每个都能看见、能点。
 */
const labelOffsets = computed(() => {
  const groups = new Map<string, string[]>()
  for (const edge of props.graph.edges) {
    const a = nodeAt(edge.source)
    const b = nodeAt(edge.target)
    if (!a || !b) continue
    const key = `${Math.round((a.x + b.x) / 2)}:${Math.round((a.y + b.y) / 2)}`
    const list = groups.get(key) ?? []
    list.push(edge.id)
    groups.set(key, list)
  }
  const offsets = new Map<string, { dx: number; dy: number }>()
  for (const [, ids] of groups) {
    ids.forEach((id, index) => {
      // 以组中心为基准上下排开，单个标签不动
      const step = 22
      const shift = (index - (ids.length - 1) / 2) * step
      offsets.set(id, { dx: 0, dy: shift })
    })
  }
  return offsets
})

const midpointOf = (edge: RelationGraphEdge) => {
  const a = nodeAt(edge.source)
  const b = nodeAt(edge.target)
  if (!a || !b) return { x: 0, y: 0 }
  const offset = labelOffsets.value.get(edge.id) ?? { dx: 0, dy: 0 }
  return { x: (a.x + b.x) / 2 + offset.dx, y: (a.y + b.y) / 2 + offset.dy }
}

/* ---------------- 点亮与联动 ---------------- */

const edges = computed(() => [...props.graph.edges].sort((x, y) => gradeWeight(y.grade) - gradeWeight(x.grade)))
const shownEdges = computed(() => edges.value.filter((_edge, index) => index < edges.value.length * props.reveal))
const edgeOn = (edge: RelationGraphEdge) => shownEdges.value.includes(edge)
const nodeIndex = (id: string) => layout.value.nodes.findIndex((item) => item.node.id === id)
const nodeOn = (node: RelationGraphNode) => nodeIndex(node.id) < layout.value.nodes.length * Math.min(1, props.reveal * 1.6 + 0.2)
const nodeDelay = (node: RelationGraphNode) => `${nodeIndex(node.id) * 60}ms`

const relatedTo = (id: string | null): Set<string> => {
  const set = new Set<string>()
  if (!id) return set
  set.add(id)
  for (const edge of shownEdges.value) {
    if (edge.id === id) {
      set.add(edge.source)
      set.add(edge.target)
    } else if (edge.source === id || edge.target === id) {
      set.add(edge.id)
      set.add(edge.source)
      set.add(edge.target)
    }
  }
  return set
}

const highlight = computed(() => relatedTo(hover.value ?? props.focus))
const dimNode = (node: RelationGraphNode) => highlight.value.size > 0 && !highlight.value.has(node.id)
const dimEdge = (edge: RelationGraphEdge) => highlight.value.size > 0 && !highlight.value.has(edge.id)
const flowing = (edge: RelationGraphEdge) => props.active || hover.value === edge.id || (hover.value !== null && (edge.source === hover.value || edge.target === hover.value))


const radiusOf = (node: RelationGraphNode) => {
  if (node.kind !== 'bidder') return props.compact ? 4 : 6
  return props.compact ? 5 : 11
}

/** 估一行字的宽度：汉字按字号算，数字与字母按 0.58 倍算；用来把标签压回画布内，不让它被裁切 */
const estimateWidth = (text: string, size: number): number =>
  [...text].reduce((sum, char) => sum + (/[\u4e00-\u9fff]/.test(char) ? size : size * 0.58), 0)

/**
 * 投标人的名字放在外圈之外。三条规则，都是为了让字不压在节点上：
 * 1. 上下的节点：名字与副标都往圆外排（上侧在上、下侧在下），水平居中；
 * 2. 左右两侧的节点：先看那一侧留白够不够放下最宽的一行；够就贴着节点向外排；
 * 3. 不够（节点靠近画布边缘）：不硬挤，改成放在节点上方或下方居中——压回画布内会把字推回节点上。
 */
const labelOf = (node: RelationGraphNode) => {
  const item = nodeAt(node.id)
  if (!item) return null
  const { cx, cy, w, h } = layout.value
  const dx = item.x - cx
  const dy = item.y - cy
  const length = Math.hypot(dx, dy) || 1
  const pad = props.compact ? 10 : 20
  const r = radiusOf(node)
  const nameWidth = estimateWidth(layout.value.names[node.id] ?? '', 13)
  const subWidth = item.node.sub ? estimateWidth(item.node.sub, 11.5) : 0
  const widest = Math.max(nameWidth, subWidth)
  const limit = h - (props.compact ? 16 : 42)

  // 上下两侧：垂直排，水平居中，左右各留出最宽一行的一半
  const vertical = Math.abs(dx / length) < 0.3 || Math.abs(dy) < length * 0.35
  const preferred = dx > 0 ? 'start' : 'end'
  const sideRoom = preferred === 'start' ? w - (item.x + pad) : item.x - pad
  const sideFits = !vertical && widest + 8 <= sideRoom

  if (!sideFits) {
    // 放在节点上方（上半）或下方（下半），水平居中
    const above = dy <= 0
    const subY0 = above ? item.y - r - 7 : item.y + r + 17
    const labelY0 = above ? subY0 - 16 : subY0
    const subY = above ? subY0 : subY0 + 16
    const shift = Math.max(0, subY - limit)
    const x = Math.min(Math.max(item.x, widest / 2 + 6), w - widest / 2 - 6)
    return { x, labelY: labelY0 - shift, subY: subY - shift, anchor: 'middle' as const, width: widest }
  }

  const x = preferred === 'start' ? item.x + r + 14 : item.x - r - 14
  const labelY = item.y - 4
  const subY = labelY + 16
  const shift = Math.max(0, subY - limit)
  return { x, labelY: labelY - shift, subY: subY - shift, anchor: preferred as 'start' | 'end', width: widest }
}

/** 名字与副标底下垫一块很淡的屏底色：连线从这一带穿过时，字不会被红线糊住 */
function plateOf(label: { x: number; labelY: number; anchor: 'start' | 'end' | 'middle'; width: number } | null) {
  if (!label) return null
  const pad = 7
  const width = Math.max(label.width, 40) + pad * 2
  const x = label.anchor === 'start' ? label.x - pad : label.anchor === 'end' ? label.x - width + pad : label.x - width / 2
  return { x, y: label.labelY - 13, width, height: 33 }
}

const kinds = computed(() => [...new Set(props.graph.nodes.map((node) => node.kind))])

watch(
  () => props.graph,
  () => {
    hover.value = null
  },
)
</script>

<template>
  <div ref="host" class="scope relative w-full" :style="{ height: `${compact ? Math.min(height, 150) : height}px` }" data-graph>
    <!-- 入场扫描光：一条很淡的光从左侧掠到右侧，只播一次 -->
    <div v-if="enter" class="scope-sweep" aria-hidden="true" />

    <svg :viewBox="`0 0 ${layout.w} ${layout.h}`" class="block h-full w-full" role="img" aria-label="投标人关系图谱">
      <g v-for="edge in edges" :key="edge.id" :class="['scope-edge', dimEdge(edge) && 'is-dim']" @mouseenter="hover = edge.id" @mouseleave="hover = null" @click="emit('edge', edge)">
        <path
          :d="pathOf(edge)"
          pathLength="1"
          fill="none"
          :stroke="toneOf(edge.grade)"
          :stroke-width="1.2 + gradeWeight(edge.grade) * 0.9"
          stroke-linecap="round"
          :opacity="edgeOn(edge) ? 0.92 : 0.1"
          :class="edgeOn(edge) ? 'is-on' : ''"
        />
        <path v-if="edgeOn(edge) && flowing(edge)" :d="pathOf(edge)" fill="none" stroke="var(--signal)" :stroke-width="1.4 + gradeWeight(edge.grade) * 0.7" stroke-linecap="round" class="scope-flow" />
        <!-- 透明的粗线：方便点到 -->
        <path :d="pathOf(edge)" fill="none" stroke="transparent" stroke-width="14" class="cursor-pointer" />
        <g v-if="!compact && edgeOn(edge) && edge.count > 1" class="cursor-pointer" @mouseenter="hover = edge.id" @click="emit('edge', edge)">
          <rect :x="midpointOf(edge).x - 9" :y="midpointOf(edge).y - 9" width="18" height="18" rx="5" fill="var(--ink-2)" stroke="var(--ink-border)" />
          <text :x="midpointOf(edge).x" :y="midpointOf(edge).y + 4" text-anchor="middle" class="num" fill="var(--ink-text)" font-size="12">{{ edge.count }}</text>
        </g>
      </g>

      <g
        v-for="item in layout.nodes"
        :key="item.node.id"
        :class="['scope-node', dimNode(item.node) && 'is-dim', nodeOn(item.node) && 'is-on']"
        :style="{ transitionDelay: nodeOn(item.node) ? nodeDelay(item.node) : '0ms' }"
        @mouseenter="hover = item.node.id"
        @mouseleave="hover = null"
        @click="emit('node', item.node)"
      >
        <circle :cx="item.x" :cy="item.y" :r="radiusOf(item.node) + 11" fill="transparent" class="cursor-pointer" />
        <circle v-if="item.node.kind === 'bidder' && item.node.grade" :cx="item.x" :cy="item.y" :r="radiusOf(item.node) + 5" fill="none" :stroke="toneOf(item.node.grade)" stroke-width="1.5" opacity="0.35" />
        <template v-if="item.node.kind === 'price'">
          <rect :x="item.x - radiusOf(item.node)" :y="item.y - radiusOf(item.node)" :width="radiusOf(item.node) * 2" :height="radiusOf(item.node) * 2" rx="1.5" fill="var(--ink-2)" stroke="var(--ink-text-dim)" stroke-width="1.4" :transform="`rotate(45 ${item.x} ${item.y})`" />
        </template>
        <template v-else-if="item.node.kind === 'history'">
          <rect :x="item.x - radiusOf(item.node)" :y="item.y - radiusOf(item.node)" :width="radiusOf(item.node) * 2" :height="radiusOf(item.node) * 2" rx="2" fill="var(--ink-2)" stroke="var(--ink-text-dim)" stroke-width="1.4" stroke-dasharray="3 2" />
        </template>
        <template v-else-if="item.node.kind === 'person'">
          <circle :cx="item.x" :cy="item.y" :r="radiusOf(item.node)" fill="var(--ink-2)" stroke="var(--ink-text)" stroke-width="1.4" />
        </template>
        <template v-else>
          <circle :cx="item.x" :cy="item.y" :r="radiusOf(item.node)" fill="var(--ink-2)" :stroke="toneOf(item.node.grade)" :stroke-width="compact ? 2 : 2.4" />
          <circle :cx="item.x" :cy="item.y" :r="compact ? 1.8 : 3.4" fill="item.node.grade && item.node.grade !== '未发现异常' ? toneOf(item.node.grade) : 'var(--ink-text-dim)'" />
        </template>
          <template v-if="!compact">
            <rect
              v-if="item.node.kind === 'bidder' && plateOf(labelOf(item.node))"
              :x="plateOf(labelOf(item.node))!.x"
              :y="plateOf(labelOf(item.node))!.y"
              :width="plateOf(labelOf(item.node))!.width"
              :height="plateOf(labelOf(item.node))!.height"
              rx="4"
              fill="var(--ink)"
              opacity="0.86"
            />
            <text v-if="item.node.kind === 'bidder' && labelOf(item.node)" :x="labelOf(item.node)!.x" :y="labelOf(item.node)!.labelY" :text-anchor="labelOf(item.node)!.anchor" fill="var(--ink-text)" font-size="13" font-weight="500" class="scope-label">{{ layout.names[item.node.id] }}</text>
            <text v-if="item.node.kind === 'bidder' && item.node.sub && labelOf(item.node)" :x="labelOf(item.node)!.x" :y="labelOf(item.node)!.subY" :text-anchor="labelOf(item.node)!.anchor" fill="var(--ink-text-dim)" font-size="11.5" class="num scope-label-dim">{{ item.node.sub }}</text>
          <template v-if="item.node.kind !== 'bidder'">
            <g v-if="hover === item.node.id || focus === item.node.id">
              <text
                :x="item.x > layout.cx ? item.x - radiusOf(item.node) - 8 : item.x + radiusOf(item.node) + 8"
                :y="item.y + 4"
                :text-anchor="item.x > layout.cx ? 'end' : 'start'"
                fill="var(--ink-text)"
                font-size="12"
                font-weight="500"
                class="scope-label"
              >{{ item.node.label }}</text>
              <text
                v-if="item.node.sub"
                :x="item.x > layout.cx ? item.x - radiusOf(item.node) - 8 : item.x + radiusOf(item.node) + 8"
                :y="item.y + 19"
                :text-anchor="item.x > layout.cx ? 'end' : 'start'"
                fill="var(--ink-text-dim)"
                font-size="11.5"
                class="scope-label-dim"
              >{{ item.node.sub }}</text>
            </g>
          </template>
        </template>
      </g>
    </svg>

    <!-- 图例：第一行是四类节点与线宽，第二行是人员、报价、历史项目各自的值 -->
    <div v-if="!compact" class="pointer-events-none absolute inset-x-4 bottom-6 flex flex-col gap-1.5 text-xs text-ink-text-dim">
      <div class="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span v-if="kinds.includes('bidder')" class="flex items-center gap-1.5"><i class="inline-block size-2.5 rounded-full border-2 border-ink-text" />投标人</span>
        <span v-if="kinds.includes('person')" class="flex items-center gap-1.5"><i class="inline-block size-2 rounded-full bg-ink-text" />人员</span>
        <span v-if="kinds.includes('price')" class="flex items-center gap-1.5"><i class="inline-block size-2 rotate-45 bg-ink-text" />报价</span>
        <span v-if="kinds.includes('history')" class="flex items-center gap-1.5"><i class="inline-block size-2 border border-dashed border-ink-text" />历史项目</span>
        <span class="ml-1 flex items-center gap-1.5"><i class="block h-[3px] w-5 rounded-full" :style="{ background: NODE_TONE.high }" />重点核查</span>
        <span class="flex items-center gap-1.5"><i class="block h-[2px] w-5 rounded-full" :style="{ background: NODE_TONE.suspect }" />疑似异常</span>
        <span class="flex items-center gap-1.5"><i class="block h-px w-5" :style="{ background: NODE_TONE.watch }" />一般关注</span>
      </div>
      <div v-if="layout.hubLegend.length" class="pointer-events-auto flex flex-wrap items-center gap-x-4 gap-y-1 text-ink-text">
        <span v-for="group in layout.hubLegend" :key="group.kind" class="flex flex-wrap items-center gap-x-2">
          <span class="text-ink-text-dim">{{ KIND_NAME[group.kind] }}</span>
          <button
            v-for="node in group.nodes"
            :key="node.id"
            type="button"
            class="rounded-xs px-1 text-ink-text underline decoration-ink-border decoration-dotted underline-offset-4 transition-colors hover:text-signal"
            @mouseenter="hover = node.id"
            @mouseleave="hover = null"
            @focus="hover = node.id"
            @blur="hover = null"
          >{{ node.label }}</button>
        </span>
      </div>
    </div>

    <div v-if="!compact && !graph.edges.length" class="pointer-events-none absolute inset-0 flex items-center justify-center">
      <p class="text-sm text-ink-text-dim">没有发现投标人之间的关联</p>
    </div>
    <div v-if="!compact" class="absolute top-3 left-4"><slot name="status" /></div>
  </div>
</template>

<style scoped>
/* 入场扫描光：一道很淡的竖向光带，1.6 秒从左侧掠到右侧，之后不再出现 */
.scope-sweep {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
  background: linear-gradient(90deg, transparent 0%, rgba(56, 214, 245, 0.12) 45%, rgba(56, 214, 245, 0.2) 50%, rgba(56, 214, 245, 0.12) 55%, transparent 100%);
  background-size: 26% 100%;
  background-repeat: no-repeat;
  animation: scope-sweep 1600ms var(--ease-out) 1 both;
}
@keyframes scope-sweep {
  from {
    background-position: -30% 0;
    opacity: 0;
  }
  15% {
    opacity: 1;
  }
  85% {
    opacity: 1;
  }
  to {
    background-position: 130% 0;
    opacity: 0;
  }
}

/* 文字压在连线上也看得清：先用屏底色描一圈粗边，再填字。
   等级线最粗 3px、底下一层 6px 柔光，描边要盖过它，所以给到 5px；
   副标字小、颜色浅，描边略细一档。 */
.scope-label {
  paint-order: stroke;
  stroke: var(--ink);
  stroke-width: 5px;
  stroke-linejoin: round;
}
.scope-label-dim {
  paint-order: stroke;
  stroke: var(--ink);
  stroke-width: 4.5px;
  stroke-linejoin: round;
}
.scope-node {
  opacity: 0;
  transition: opacity 320ms var(--ease-out);
  cursor: pointer;
}
.scope-node.is-on {
  opacity: 1;
}
.scope-edge path {
  transition: opacity 240ms var(--ease-out);
}
.scope-edge.is-dim {
  opacity: 0.18;
}
.scope-node.is-dim {
  opacity: 0.22;
}
/* 连线从一头画到另一头 */
.scope-edge path.is-on {
  stroke-dasharray: 1;
  animation: scope-draw 620ms var(--ease-out) both;
}
@keyframes scope-draw {
  from {
    stroke-dashoffset: 1;
  }
  to {
    stroke-dashoffset: 0;
  }
}
/* 流动的信号：分析进行中或悬停时 */
.scope-flow {
  stroke-dasharray: 5 14;
  animation: scope-flow 1.1s linear infinite;
  pointer-events: none;
}
@keyframes scope-flow {
  to {
    stroke-dashoffset: -19;
  }
}
@media (prefers-reduced-motion: reduce) {
  .scope-edge path.is-on,
  .scope-flow,
  .scope-sweep {
    animation: none;
  }
  .scope-flow,
  .scope-sweep {
    display: none;
  }
  .scope-node {
    transition: none;
  }
}
</style>
