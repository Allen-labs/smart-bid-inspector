<script setup lang="ts">
/**
 * 标志：一只慧眼，瞳孔是一张关系网的中心。
 * 眼形取两头尖的杏叶，线粗 2；虹膜是一个菱形关系网，四个白色节点连着中间信号青的瞳孔。
 * 32 网格上画的，16 像素仍然成立。
 * 这只眼在哪儿都是活的：默认 idle（瞳孔游移、定时眨眼），全站每一处标志都如此；
 * working 在此之上加瞳孔的扫描波与搏动，给正在工作的智能体用；never 才是静止的。
 */
import { useId } from 'vue'

withDefaults(
  defineProps<{
    /** 边长（像素） */
    size?: number
    /** 只留图形，不带字 */
    compact?: boolean
    /** 图形右边的一行小字 */
    tagline?: string
    /** 字与图形画在深色底上 */
    onDark?: boolean
    /** 不画底板，只要眼睛 */
    bare?: boolean
    /** idle：游移与眨眼；working：再加扫描波与搏动；never：静止 */
    animate?: 'never' | 'idle' | 'working'
  }>(),
  { size: 32, compact: false, tagline: '', onDark: false, bare: false, animate: 'idle' },
)

const clip = `eye-${useId().replace(/[^a-zA-Z0-9]/g, '')}`
</script>

<template>
  <div class="flex min-w-0 items-center gap-2.5">
    <svg
      class="shrink-0"
      :class="[animate !== 'never' ? 'brand-live' : '', animate === 'working' ? 'brand-working' : '']"
      :style="{ width: `${size}px`, height: `${size}px` }"
      viewBox="0 0 32 32"
      role="img"
      aria-label="慧眼识标"
    >
      <defs>
        <clipPath :id="clip">
          <path d="M4.5 16C8.2 10.4 11.9 8 16 8s7.8 2.4 11.5 8c-3.7 5.6-7.4 8-11.5 8s-7.8-2.4-11.5-8Z" />
        </clipPath>
      </defs>
      <rect v-if="!bare" width="32" height="32" rx="8" :fill="onDark ? '#1f2e5c' : '#13265a'" />
      <!-- 整只眼：眨眼时上下合拢，连眼形一起收，不靠盖一块底色，深浅底与渐变上都成立 -->
      <g class="brand-eye">
        <!-- 瞳孔的扫描波：只在工作时出现 -->
        <g v-if="animate === 'working'" :clip-path="`url(#${clip})`">
          <circle class="brand-wave" cx="16" cy="16" r="2.2" fill="none" stroke="var(--signal)" stroke-width="0.9" />
          <circle class="brand-wave brand-wave-2" cx="16" cy="16" r="2.2" fill="none" stroke="var(--signal)" stroke-width="0.9" />
        </g>
        <!-- 菱形关系网：四个节点连着瞳孔 -->
        <g class="brand-network" stroke="#ffffff" stroke-width="0.85" opacity="0.82">
          <path d="M16 16 16 10.9M16 16 20.9 16M16 16 16 21.1M16 16 11.1 16" />
          <path d="M16 10.9 20.9 16 16 21.1 11.1 16Z" fill="none" />
        </g>
        <g class="brand-network" fill="#ffffff">
          <circle cx="16" cy="10.9" r="1.35" />
          <circle cx="20.9" cy="16" r="1.35" />
          <circle cx="16" cy="21.1" r="1.35" />
          <circle cx="11.1" cy="16" r="1.35" />
        </g>
        <circle class="brand-pupil" cx="16" cy="16" r="2.15" fill="var(--signal)" />
        <!-- 眼形 -->
        <path
          d="M4.5 16C8.2 10.4 11.9 8 16 8s7.8 2.4 11.5 8c-3.7 5.6-7.4 8-11.5 8s-7.8-2.4-11.5-8Z"
          fill="none"
          stroke="#ffffff"
          stroke-width="2"
          stroke-linejoin="round"
        />
      </g>
    </svg>
    <div v-if="!compact" class="min-w-0 leading-tight">
      <p class="truncate text-[16.5px] font-semibold tracking-[0.01em]" :class="onDark ? 'text-white' : 'text-foreground'">慧眼识标</p>
      <p v-if="tagline" class="mt-0.5 truncate text-xs" :class="onDark ? 'text-white/60' : 'text-muted-foreground'">{{ tagline }}</p>
    </div>
  </div>
</template>

<style scoped>
/* 眼睛每隔几秒眨一次：整只眼上下合拢再睁开 */
.brand-eye {
  transform-origin: 16px 16px;
  transform-box: view-box;
  animation: brand-blink 5.2s ease-in-out infinite;
}
/* 瞳孔与网络一起轻微游移，像在打量 */
.brand-live .brand-network,
.brand-live .brand-pupil {
  transform-origin: 16px 16px;
  transform-box: view-box;
  animation: brand-glance 5.2s ease-in-out infinite;
}
.brand-working .brand-pupil {
  animation:
    brand-glance 5.2s ease-in-out infinite,
    brand-beat 2.6s ease-out infinite;
}
.brand-wave {
  transform-box: view-box;
  transform-origin: 16px 16px;
  animation: brand-ripple 2.6s ease-out infinite;
}
.brand-wave-2 {
  animation-delay: 1.3s;
}
@keyframes brand-ripple {
  from {
    transform: scale(1);
    opacity: 0.7;
  }
  to {
    transform: scale(4.4);
    opacity: 0;
  }
}
@keyframes brand-beat {
  0%,
  100% {
    transform: scale(1);
  }
  18% {
    transform: scale(1.18);
  }
}
@keyframes brand-glance {
  0%,
  100% {
    translate: 0 0;
  }
  24% {
    translate: 1.1px -0.5px;
  }
  52% {
    translate: 0 0;
  }
  76% {
    translate: -1px 0.4px;
  }
}
@keyframes brand-blink {
  0%,
  90%,
  100% {
    transform: scaleY(1);
  }
  94% {
    transform: scaleY(0.06);
  }
  98% {
    transform: scaleY(1);
  }
}
@media (prefers-reduced-motion: reduce) {
  .brand-eye,
  .brand-live .brand-network,
  .brand-live .brand-pupil,
  .brand-working .brand-pupil,
  .brand-wave {
    animation: none;
  }
}
</style>
