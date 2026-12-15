<script setup lang="ts">
/**
 * 品牌标志：双页见证。
 * 两份原件共同展开，中间用一枚信号青方块标出“相同之处”。
 * 与登录页、品牌规范页同一套图形：36×32 线性双页，左页品牌深蓝、右页浅蓝，中心信号青。
 * 不再使用底板方块；任何页面、任何底色下都是同一造型。
 * 默认静止，只有智能体确实在跑时才加一道扫描线。
 */
import { useId } from 'vue'

const props = withDefaults(
  defineProps<{
    /** 边长（像素） */
    size?: number
    /** 只留图形，不带字 */
    compact?: boolean
    /** 图形右边的一行小字 */
    tagline?: string
    /** 画在深色底上 */
    onDark?: boolean
    /** 保留参数兼容旧调用；当前标志本身不带底板 */
    bare?: boolean
    /** never：静止（默认）；working：加一道扫描，仅用于进行态 */
    animate?: 'never' | 'working'
    /** 品牌字条字号 */
    titleSize?: number
  }>(),
  { size: 32, compact: false, tagline: '', onDark: false, bare: false, animate: 'never', titleSize: 16 },
)

const uid = useId().replace(/[^a-zA-Z0-9]/g, '')
const clipId = `witness-${uid}`
const strokeLeft = props.onDark ? '#f3f7ff' : '#2447b8'
const strokeRight = '#91accd'
</script>

<template>
  <div class="flex min-w-0 items-center gap-2.5">
    <svg
      class="shrink-0"
      :class="props.animate === 'working' ? 'brand-working' : ''"
      :style="{ width: `${props.size}px`, height: `${Math.round((props.size * 32) / 36)}px` }"
      viewBox="0 0 36 32"
      role="img"
      aria-label="慧眼识标"
    >
      <defs>
        <clipPath :id="clipId">
          <rect x="2" y="4" width="32" height="25" />
        </clipPath>
      </defs>
      <g fill="none" stroke-linejoin="round" stroke-width="2.4">
        <path d="M16 7C12 4.5 8 4 3 5.5V26c5-1.5 9-1 13 1.5V7Z" :stroke="strokeLeft" />
        <path d="M20 7c4-2.5 8-3 13-1.5V26c-5-1.5-9-1-13 1.5V7Z" :stroke="strokeRight" />
      </g>
      <path d="M14 13h8v7h-8Z" fill="#38d6f5" />
      <g v-if="props.animate === 'working'" :clip-path="`url(#${clipId})`">
        <rect class="brand-scan" x="2" y="4" width="32" height="1.6" fill="#38d6f5" opacity="0.85" />
      </g>
    </svg>
    <div v-if="!props.compact" class="min-w-0 leading-tight">
      <p
        class="truncate font-semibold tracking-[0.02em]"
        :style="{ fontSize: `${props.titleSize}px` }"
        :class="props.onDark ? 'text-white' : 'text-foreground'"
      >
        慧眼识标
      </p>
      <p
        v-if="props.tagline"
        class="mt-0.5 truncate text-xs"
        :class="props.onDark ? 'text-white/60' : 'text-muted-foreground'"
      >
        {{ props.tagline }}
      </p>
    </div>
  </div>
</template>
