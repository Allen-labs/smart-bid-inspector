<script setup lang="ts">
/**
 * 登录页的关系网络。
 * 节点是仪表式的双层环：外环是等级轨道，内圈是编号；连线是带弧度的信号线，
 * 线上挂关系说明、线下挂证据编号，线上还有一小段光在流（表示比对正在进行）。
 * 两幕：重点核查 / 未见异常。第二幕不画连线——没有关系就不该有线。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { SCOPE_SCENARIOS, toneVar, type ScopeScenario } from '@/components/login/scopeGraphs'

withDefaults(defineProps<{ active?: boolean }>(), { active: true })
const emit = defineEmits<{ change: [scenario: ScopeScenario] }>()

const index = ref(0)
const run = ref(0)
const scenario = computed<ScopeScenario>(() => SCOPE_SCENARIOS[index.value]!)
watch(index, () => emit('change', scenario.value), { immediate: true })

const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

let timer = 0
const HOLD = [9500, 6000]

function schedule(): void {
  window.clearTimeout(timer)
  if (reduceMotion) return
  timer = window.setTimeout(() => {
    index.value = (index.value + 1) % SCOPE_SCENARIOS.length
    run.value += 1
    schedule()
  }, HOLD[index.value] ?? 9500)
}

onMounted(schedule)
onBeforeUnmount(() => window.clearTimeout(timer))

const point = (id: string) => scenario.value.nodes.find((node) => node.id === id)!

/** 二次贝塞尔的路径与中点：两端各收进节点半径，弧线不从圆环里穿出去 */
function curveOf(edge: { from: string; to: string; bow: number }) {
  const a = point(edge.from)
  const b = point(edge.to)
  const dx = b.x - a.x
  const dy = b.y - a.y
  const length = Math.hypot(dx, dy) || 1
  const ux = dx / length
  const uy = dy / length
  const pad = 30
  const x1 = a.x + ux * pad
  const y1 = a.y + uy * pad
  const x2 = b.x - ux * pad
  const y2 = b.y - uy * pad
  const cx = (x1 + x2) / 2 + -uy * edge.bow
  const cy = (y1 + y2) / 2 + ux * edge.bow
  return {
    d: `M${x1} ${y1}Q${cx} ${cy} ${x2} ${y2}`,
    mid: { x: (x1 + 2 * cx + x2) / 4, y: (y1 + 2 * cy + y2) / 4 },
  }
}

const ordered = computed(() => scenario.value.nodes)
const nodeDelay = (i: number) => `${i * 130}ms`
const edgeDelay = (i: number) => `${760 + i * 520}ms`
const labelDelay = (i: number) => `${1120 + i * 520}ms`
const badgeDelay = (i: number) => `${1220 + i * 520}ms`
const verdictDelay = '1100ms'

const toneColor = toneVar
</script>

<template>
  <div class="relative h-full w-full" :class="active ? '' : 'opacity-60'" data-login-network>
    <svg viewBox="0 0 640 356" class="block h-full w-full" role="img" aria-label="投标人关系网络">
      <defs>
        <radialGradient id="login-halo-high" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0.35" stop-color="var(--scope-high)" stop-opacity="0.26" />
          <stop offset="1" stop-color="var(--scope-high)" stop-opacity="0" />
        </radialGradient>
        <radialGradient id="login-halo-suspect" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0.35" stop-color="var(--scope-suspect)" stop-opacity="0.22" />
          <stop offset="1" stop-color="var(--scope-suspect)" stop-opacity="0" />
        </radialGradient>
        <radialGradient id="login-halo-ok" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0.35" stop-color="var(--scope-ok)" stop-opacity="0.14" />
          <stop offset="1" stop-color="var(--scope-ok)" stop-opacity="0" />
        </radialGradient>
        <filter id="login-soft" x="-40%" y="-40%" width="180%" height="180%">
          <feGaussianBlur stdDeviation="3" />
        </filter>
      </defs>

      <g :key="run">
        <!-- 连线：底层一条柔光，上面一条实线，再叠一段流动的光 -->
        <g v-for="(edge, i) in scenario.edges" :key="edge.id">
          <path
            :d="curveOf(edge).d"
            fill="none"
            :stroke="toneColor(edge.tone)"
            stroke-width="6"
            stroke-linecap="round"
            opacity="0.14"
            filter="url(#login-soft)"
            class="edge-glow"
            :style="{ animationDelay: edgeDelay(i) }"
          />
          <path
            :d="curveOf(edge).d"
            fill="none"
            :stroke="toneColor(edge.tone)"
            :stroke-width="edge.tone === 'high' ? 2 : 1.6"
            stroke-linecap="round"
            pathLength="1"
            class="edge"
            :style="{ animationDelay: edgeDelay(i) }"
          />
          <path
            :d="curveOf(edge).d"
            fill="none"
            stroke="var(--signal)"
            :stroke-width="edge.tone === 'high' ? 1.8 : 1.4"
            stroke-linecap="round"
            class="edge-flow"
            :style="{ animationDelay: labelDelay(i) }"
          />
          <!-- 关系说明：贴在弧线中点的上方 -->
          <g class="edge-label" :style="{ animationDelay: labelDelay(i) }">
            <text
              :x="curveOf(edge).mid.x"
              :y="curveOf(edge).mid.y - 13"
              text-anchor="middle"
              fill="var(--ink-text)"
              font-size="12.5"
              font-weight="500"
              class="halo"
            >
              {{ edge.label }}
            </text>
          </g>
          <!-- 证据徽标：贴在弧线中点的下方 -->
          <g class="edge-label" :style="{ animationDelay: badgeDelay(i) }">
            <rect
              :x="curveOf(edge).mid.x - 31"
              :y="curveOf(edge).mid.y + 4"
              width="62"
              height="18"
              rx="9"
              fill="var(--ink)"
              :stroke="toneColor(edge.tone)"
              stroke-opacity="0.45"
            />
            <text
              :x="curveOf(edge).mid.x"
              :y="curveOf(edge).mid.y + 17"
              text-anchor="middle"
              fill="var(--ink-text-dim)"
              font-size="10.5"
              class="num"
            >
              {{ edge.evidence }}
            </text>
          </g>
        </g>

        <!-- 节点：外圈光晕 + 等级轨道 + 内芯 -->
        <g v-for="(node, i) in ordered" :key="node.id" class="node" :style="{ animationDelay: nodeDelay(i) }">
          <circle :cx="node.x" :cy="node.y" r="30" :fill="node.tone === 'high' ? 'url(#login-halo-high)' : node.tone === 'suspect' ? 'url(#login-halo-suspect)' : 'transparent'" opacity="0.7" />
          <circle :cx="node.x" :cy="node.y" r="22" fill="transparent" stroke="rgba(232, 237, 246, 0.18)" stroke-width="1" />
          <circle
            :cx="node.x"
            :cy="node.y"
            r="22"
            fill="none"
            :stroke="toneColor(node.tone)"
            stroke-width="2.2"
            stroke-linecap="round"
            :stroke-dasharray="node.tone === 'ok' ? '138 0' : node.tone === 'high' ? '104 34' : '76 62'"
            :transform="`rotate(-90 ${node.x} ${node.y})`"
            class="track"
            :style="{ animationDelay: nodeDelay(i) }"
          />
          <circle :cx="node.x" :cy="node.y" r="15" fill="var(--ink)" :stroke="toneColor(node.tone)" stroke-width="1" stroke-opacity="0.5" />
          <text :x="node.x" :y="node.y + 4.5" text-anchor="middle" :fill="toneColor(node.tone)" font-size="12" font-weight="600" class="num">
            {{ node.index }}
          </text>
          <text :x="node.x" :y="node.y + 40" text-anchor="middle" fill="var(--ink-text)" font-size="12.5" font-weight="500" class="halo">
            {{ node.label }}
          </text>
          <text :x="node.x" :y="node.y + 55" text-anchor="middle" fill="var(--ink-text-dim)" font-size="10.5" class="halo-dim">
            {{ node.meta }}
          </text>
        </g>

        <!-- 干净那一幕：中间一个结论徽标，不画任何连线 -->
        <g v-if="scenario.verdict" class="edge-label" :style="{ animationDelay: verdictDelay }">
          <rect x="232" y="162" width="196" height="32" rx="16" fill="var(--ink-2)" stroke="var(--scope-ok)" stroke-opacity="0.45" />
          <circle cx="252" cy="178" r="3.5" fill="var(--scope-ok)" />
          <text x="338" y="182.5" text-anchor="middle" fill="var(--scope-ok)" font-size="12.5" font-weight="500">{{ scenario.verdict }}</text>
        </g>
      </g>
    </svg>
  </div>
</template>

<style scoped>
.node {
  opacity: 0;
  transform-box: fill-box;
  transform-origin: center;
  animation: node-in 460ms var(--ease-out) both;
}
.track {
  opacity: 0;
  animation: track-in 620ms var(--ease-out) both;
}
.edge {
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: edge-draw 680ms var(--ease-out) both;
}
.edge-glow {
  opacity: 0;
  animation: glow-in 800ms var(--ease-out) both;
}
.edge-label {
  opacity: 0;
  animation: label-in 380ms var(--ease-out) both;
}
.edge-flow {
  opacity: 0;
  stroke-dasharray: 3 26;
  animation:
    label-in 300ms var(--ease-out) both,
    flow 1.6s linear infinite;
}
.halo {
  paint-order: stroke;
  stroke: var(--ink);
  stroke-width: 4px;
  stroke-linejoin: round;
}
.halo-dim {
  paint-order: stroke;
  stroke: var(--ink);
  stroke-width: 3.5px;
}
@keyframes node-in {
  from {
    opacity: 0;
    transform: scale(0.72);
  }
  to {
    opacity: 1;
    transform: scale(1);
  }
}
@keyframes track-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@keyframes edge-draw {
  from {
    stroke-dashoffset: 1;
  }
  to {
    stroke-dashoffset: 0;
  }
}
@keyframes glow-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 0.18;
  }
}
@keyframes label-in {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
@keyframes flow {
  to {
    stroke-dashoffset: -29;
  }
}
@media (prefers-reduced-motion: reduce) {
  .node,
  .track,
  .edge,
  .edge-glow,
  .edge-label,
  .edge-flow {
    animation: none;
    opacity: 1;
    stroke-dashoffset: 0;
  }
  .edge-glow {
    opacity: 0.18;
  }
}
</style>
