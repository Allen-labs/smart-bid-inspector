<script lang="ts">
/**
 * 分步引导的状态与路线：每一步都把用户带到真实页面、高亮真实控件，
 * 用户可以就地操作，也可以上一步/下一步/跳过。找不到锚点的步骤只讲不做锚点。
 */
import { reactive } from 'vue'

export interface TourStep {
  /** 这一步落到哪个页面；占位符按开始引导时选定的项目替换 */
  route: string
  title: string
  body: string
  /** 要高亮的真实控件（CSS 选择器；找不到就按文字找，再找不到就只出提示卡） */
  selector?: string
  /** 选择器给不到时，按按钮或链接的文字找入口 */
  anchorText?: string
}

export const tour = reactive({
  /** -1 关闭；0..n 当前步 */
  step: -1,
  /** 后两步要用一个真实项目；开始引导时选定 */
  projectId: '',
})

export const TOUR_STEPS: TourStep[] = [
  {
    route: '/projects',
    title: '第 1 步 · 新建项目并上传材料',
    body: '项目从这里建。新建项目后，把招标文件、各家投标文件和开标记录一次传齐，材料齐了才能开始分析。',
    selector: 'aside[data-nav] nav a[href="/projects"]',
  },
  {
    route: '__PROJECT_ANALYSIS__',
    title: '第 2 步 · 看关联组与关系图谱',
    body: '在项目页点“开始分析”，线索会聚成关联组：哪几家可能是一组、依据是什么、还缺什么材料，都在分析页上，关系图谱画在示波屏里。',
    anchorText: '开始分析',
  },
  {
    route: '__PROJECT_REPORT__',
    title: '第 3 步 · 复核并导出风险分析报告',
    body: '逐条线索回到原文复核，确认后在“报告”页签导出风险分析报告，结论连着证据一起成稿。',
    anchorText: '报告',
  },
]

export function tourStart(projectId: string) {
  tour.projectId = projectId
  tour.step = 0
}

export function tourStepRoute(step: number): string {
  const def = TOUR_STEPS[step]
  if (!def) return '/'
  if (!tour.projectId) {
    // 手头还没有项目：后两步先回项目页，讲清从哪里开始
    return def.route.startsWith('__PROJECT') ? '/projects' : def.route
  }
  return def.route
    .replace('__PROJECT_ANALYSIS__', `/projects/${tour.projectId}/analysis`)
    .replace('__PROJECT_REPORT__', `/projects/${tour.projectId}/report`)
}

export function tourNext() {
  if (tour.step < TOUR_STEPS.length - 1) tour.step += 1
  else tourClose()
}

export function tourPrev() {
  if (tour.step > 0) tour.step -= 1
  else tourClose()
}

export function tourClose() {
  tour.step = -1
}
</script>

<script setup lang="ts">
/**
 * 分步引导的提示卡：跟随引导步骤把用户带到真实页面，能找到的控件就高亮带路，
 * 找不到的（页面还没渲染出那个入口）就只讲不做锚点，绝不指向不存在的东西。
 * 用户在高亮的页面里可以就地操作，引导只负责带路与讲解。
 */
import { ArrowLeft, ArrowRight, MapPin, X } from '@lucide/vue'
import { nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AgentMark from '@/components/brand/AgentMark.vue'
import { Button } from '@/components/ui/button'

const HIGHLIGHT_CLASS = 'tour-highlight'

const router = useRouter()
const anchorFound = ref(false)

function clearHighlight() {
  document.querySelectorAll(`.${HIGHLIGHT_CLASS}`).forEach((el) => el.classList.remove(HIGHLIGHT_CLASS))
}

/** 可见的按钮或链接里按文字找入口；找不到返回 null，这一步就不做锚点 */
function findByText(text: string): Element | null {
  const candidates = document.querySelectorAll('button, a, [role="button"], [role="tab"]')
  for (const el of candidates) {
    const label = (el.textContent ?? '').trim()
    if (!label.includes(text)) continue
    const box = el.getBoundingClientRect()
    if (box.width > 0 && box.height > 0) return el
  }
  return null
}

function anchorOf(step: number): Element | null {
  const def = TOUR_STEPS[step]
  if (!def) return null
  if (def.selector) {
    const el = document.querySelector(def.selector)
    if (el) return el
  }
  if (def.anchorText) return findByText(def.anchorText)
  return null
}

function highlight(step: number) {
  clearHighlight()
  anchorFound.value = false
  void nextTick()
  window.setTimeout(() => {
    const el = anchorOf(step)
    if (!el) return
    el.classList.add(HIGHLIGHT_CLASS)
    el.scrollIntoView({ block: 'center', behavior: 'smooth' })
    anchorFound.value = true
  }, 700)
}

watch(
  () => tour.step,
  (step) => {
    clearHighlight()
    if (step < 0) return
    const route = tourStepRoute(step)
    if (router.currentRoute.value.fullPath !== route) void router.push(route)
    highlight(step)
  },
)

function leave() {
  clearHighlight()
  tourClose()
}
</script>

<template>
  <div v-if="tour.step >= 0" class="no-print pointer-events-none fixed inset-x-0 top-16 z-50 flex justify-center px-4">
    <section
      class="pointer-events-auto w-full max-w-[520px] rounded-panel border border-border bg-card shadow-deep"
      aria-live="polite"
      :aria-label="TOUR_STEPS[tour.step]?.title"
    >
      <div class="flex items-start gap-3 px-5 py-4">
        <AgentMark :size="30" class="mt-0.5 shrink-0" />
        <div class="min-w-0 flex-1">
          <p class="text-sm font-semibold text-foreground">{{ TOUR_STEPS[tour.step]?.title }}</p>
          <p class="mt-1 text-[13px] leading-[1.7] text-muted-foreground">{{ TOUR_STEPS[tour.step]?.body }}</p>
          <p v-if="anchorFound" class="mt-1 flex items-center gap-1 text-[11px] text-primary">
            <MapPin :size="12" :stroke-width="1.75" aria-hidden="true" />
            页面上亮框的位置就是现在要用的地方。
          </p>
        </div>
        <button
          type="button"
          class="shrink-0 rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          aria-label="跳过引导"
          @click="leave"
        >
          <X :size="16" :stroke-width="1.75" aria-hidden="true" />
        </button>
      </div>
      <div class="flex items-center justify-between gap-2 border-t border-border px-5 py-3">
        <span class="num text-xs text-muted-foreground">{{ tour.step + 1 }} / {{ TOUR_STEPS.length }}</span>
        <div class="flex items-center gap-2">
          <Button
            v-if="tour.step > 0"
            size="sm"
            variant="ghost"
            class="text-muted-foreground hover:bg-muted hover:text-foreground"
            @click="tourPrev()"
          >
            <ArrowLeft :size="14" :stroke-width="1.75" />
            上一步
          </Button>
          <Button size="sm" @click="tourNext()">
            {{ tour.step === TOUR_STEPS.length - 1 ? '完成' : '下一步' }}
            <ArrowRight v-if="tour.step < TOUR_STEPS.length - 1" :size="14" :stroke-width="1.75" />
          </Button>
        </div>
      </div>
    </section>
  </div>
</template>

<style>
/* 引导高亮：真实控件加亮框并抬起一层，引导离开即摘掉 */
.tour-highlight {
  outline: 2px solid var(--primary) !important;
  outline-offset: 3px;
  border-radius: 6px;
  position: relative;
  z-index: 45;
  box-shadow: 0 10px 30px -8px rgba(36, 83, 197, 0.45);
}
</style>
