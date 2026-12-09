<script setup lang="ts">
/**
 * 分析进行中的进度：七步竖排，做完的写出得到了什么，正在做的一步有信号在跳，已用秒数实时走。
 *
 * 做成“仪表读数”的样子，而不是一条普通列表：
 * - 顶部一条总进度：七格填满多少格，右侧是已用时间与估算剩余；
 * - 每一步左侧是轨道：做完的填实、正在做的向外扩散一圈脉冲、等待的只有描边；
 * - 正在做的那一步后面挂一串流动的点，表示“正在读”；
 * - 完成的一步会亮一下再安静下来，扫一眼就知道走到哪了。
 */
import { computed } from 'vue'

const props = defineProps<{
  steps: Array<{ name: string; status: 'done' | 'running' | 'waiting'; note: string }>
  elapsed: number
}>()

const mmss = computed(() => {
  const seconds = Math.max(0, Math.floor(props.elapsed))
  return `${Math.floor(seconds / 60)} 分 ${String(seconds % 60).padStart(2, '0')} 秒`
})

const current = computed(() => props.steps.findIndex((step) => step.status === 'running'))
const doneCount = computed(() => props.steps.filter((step) => step.status === 'done').length)

/** 估算剩余：按已完成步数的平均耗时推，少于一步时不显示，避免“还剩 0 秒”跳来跳去 */
const remaining = computed(() => {
  if (doneCount.value === 0 || props.elapsed <= 0) return null
  const perStep = props.elapsed / doneCount.value
  const left = Math.max(0, Math.round(perStep * (props.steps.length - doneCount.value)))
  return left >= 5 ? left : null
})
</script>

<template>
  <div data-progress-steps>
    <!-- 总进度：七格 + 读数 -->
    <div class="flex flex-wrap items-center gap-3">
      <div class="flex min-w-0 flex-1 gap-1" role="progressbar" :aria-valuenow="doneCount" :aria-valuemin="0" :aria-valuemax="steps.length" :aria-label="`已完成 ${doneCount} 步，共 ${steps.length} 步`">
        <span
          v-for="step in steps"
          :key="step.name"
          class="h-1.5 flex-1 rounded-full transition-colors duration-300"
          :class="
            step.status === 'done'
              ? 'bg-primary'
              : step.status === 'running'
                ? 'progress-active'
                : 'bg-muted'
          "
        />
      </div>
      <p class="num shrink-0 text-xs text-muted-foreground">
        {{ doneCount }}/{{ steps.length }} 步 · 已用 {{ mmss }}
        <template v-if="remaining"> · 约剩 {{ remaining }} 秒</template>
      </p>
    </div>

    <ol class="relative mt-4 flex list-none flex-col gap-0">
      <li v-for="(step, index) in steps" :key="step.name" class="relative flex gap-3.5 pb-5 last:pb-0">
        <!-- 竖向轨道 -->
        <span
          v-if="index < steps.length - 1"
          class="absolute top-6 left-[9px] h-[calc(100%-16px)] w-px overflow-hidden"
          :class="index < current ? 'bg-primary/50' : 'bg-border'"
          aria-hidden="true"
        >
          <span v-if="index === current" class="progress-rail block h-1/3 w-full bg-signal" />
        </span>

        <!-- 节点 -->
        <span class="relative mt-1 flex size-[19px] shrink-0 items-center justify-center">
          <span
            v-if="step.status === 'running'"
            class="progress-pulse absolute size-[19px] rounded-full ring-2 ring-signal"
            aria-hidden="true"
          />
          <span
            class="relative z-10 flex size-[13px] items-center justify-center rounded-full border transition-colors duration-300"
            :class="
              step.status === 'done'
                ? 'border-primary bg-primary'
                : step.status === 'running'
                  ? 'border-signal bg-card'
                  : 'border-line-strong bg-card'
            "
          >
            <span v-if="step.status === 'done'" class="size-1.5 rounded-full bg-primary-foreground" />
            <span v-else-if="step.status === 'running'" class="size-1.5 animate-pulse rounded-full bg-signal" />
          </span>
        </span>

        <div class="min-w-0 flex-1">
          <p
            class="text-sm leading-[1.5]"
            :class="step.status === 'waiting' ? 'text-muted-foreground' : 'font-medium text-foreground'"
          >
            {{ step.name }}
            <span v-if="step.status === 'running'" class="ml-2 inline-flex items-center gap-1 align-middle">
              <span class="reading-dots" aria-hidden="true"><i /><i /><i /></span>
            </span>
          </p>
          <p
            v-if="step.note"
            class="mt-0.5 text-xs leading-[1.65]"
            :class="step.status === 'done' ? 'text-muted-foreground' : 'text-foreground-3'"
          >
            {{ step.status === 'waiting' ? '等待上一步完成' : step.note }}
          </p>
        </div>
      </li>
    </ol>
  </div>
</template>

<style scoped>
/* 正在做的那一格：亮度来回呼吸，不是硬闪 */
.progress-active {
  background: var(--signal);
  animation: progress-breathe 1.6s ease-in-out infinite;
}
@keyframes progress-breathe {
  0%,
  100% {
    opacity: 0.35;
  }
  50% {
    opacity: 1;
  }
}

/* 节点外扩的一圈：从节点大小扩出去并淡掉 */
.progress-pulse {
  animation: progress-pulse 1.5s ease-out infinite;
}
@keyframes progress-pulse {
  0% {
    transform: scale(0.7);
    opacity: 0.9;
  }
  70% {
    transform: scale(1.6);
    opacity: 0;
  }
  100% {
    transform: scale(1.6);
    opacity: 0;
  }
}

/* 轨道上向下走的一小段光：表示正在往下推进 */
.progress-rail {
  animation: progress-rail 1.4s ease-in-out infinite;
}
@keyframes progress-rail {
  0% {
    transform: translateY(-100%);
  }
  100% {
    transform: translateY(320%);
  }
}

/* 正在读：三个点依次亮 */
.reading-dots {
  display: inline-flex;
  gap: 2px;
  align-items: center;
}
.reading-dots i {
  display: block;
  width: 3px;
  height: 3px;
  border-radius: 999px;
  background: var(--signal);
  animation: reading-dots 1.1s ease-in-out infinite;
}
.reading-dots i:nth-child(2) {
  animation-delay: 0.16s;
}
.reading-dots i:nth-child(3) {
  animation-delay: 0.32s;
}
@keyframes reading-dots {
  0%,
  100% {
    opacity: 0.2;
    transform: translateY(0);
  }
  50% {
    opacity: 1;
    transform: translateY(-2px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .progress-active,
  .progress-pulse,
  .progress-rail,
  .reading-dots i {
    animation: none;
  }
  .progress-pulse,
  .progress-rail {
    display: none;
  }
}
</style>
