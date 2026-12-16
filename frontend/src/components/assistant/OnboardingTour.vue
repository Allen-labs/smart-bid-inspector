<script setup lang="ts">
/**
 * 首次进入的欢迎框：智能体来到屏幕中央，围绕主线三步讲清能办什么。
 * 选「开始三步引导」就进入真实的分步引导（每一步落到真实页面、高亮真实控件，见 TourCoach）；
 * 也可以先自己逛。只出现一次（记在本机）；关闭后智能体回到右下角常驻。
 */
import { FileCheck2, FileUp, Waypoints } from '@lucide/vue'
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import AgentMark from '@/components/brand/AgentMark.vue'
import { Button } from '@/components/ui/button'
import { tourStart } from '@/components/assistant/TourCoach.vue'
import { analysisSource } from '@/lib/data'

const emit = defineEmits<{ done: [] }>()
const router = useRouter()
const leaving = ref(false)

const STEPS = [
  {
    icon: FileUp,
    title: '新建项目并上传材料',
    desc: '招标文件、各家投标文件与开标记录一次上传齐全。',
  },
  {
    icon: Waypoints,
    title: '查看关联组与关系图谱',
    desc: '识别可能属于同一组的投标人，列明依据与缺失材料。',
  },
  {
    icon: FileCheck2,
    title: '复核并导出风险分析报告',
    desc: '逐条线索回到原文核对，结论与证据一并成稿。',
  },
]

function finish() {
  // 关闭即记录：无论从哪个入口离开，本机都不再自动弹
  localStorage.setItem('sbi:onboarded:v2', '1')
  leaving.value = true
  window.setTimeout(() => emit('done'), 160)
}

function goOverview() {
  finish()
  void router.push('/projects')
}

/** 进入真的分步引导：先选定一个有分析结果的项目给后两步用，没有就留空（后两步回项目页讲入口） */
async function startTour() {
  localStorage.setItem('sbi:onboarded:v2', '1')
  let projectId = ''
  try {
    const projects = await analysisSource.listProjects()
    const withAnalysis = projects.find((item) => item.analysis_count > 0) ?? projects[0]
    projectId = withAnalysis?.id ?? ''
  } catch {
    projectId = ''
  }
  leaving.value = true
  window.setTimeout(() => {
    emit('done')
    tourStart(projectId)
  }, 160)
}
</script>

<template>
  <div
    class="fixed inset-0 z-50 flex items-center justify-center p-6"
    :class="leaving ? 'opacity-0' : 'opacity-100'"
    style="transition: opacity 160ms ease"
    role="dialog"
    aria-modal="true"
    aria-label="欢迎使用慧眼识标"
  >
    <div class="absolute inset-0 bg-foreground/45" @click="finish" />
    <section class="relative w-full max-w-[560px] overflow-hidden rounded-panel border border-border bg-card text-foreground shadow-deep">
      <div class="px-8 pt-8 pb-7 text-center">
        <AgentMark :size="72" class="mx-auto" />
        <h2 class="font-display mt-4 text-[22px] font-semibold text-foreground">欢迎使用慧眼识标</h2>
        <p class="mx-auto mt-1.5 max-w-[420px] text-sm leading-[1.65] text-muted-foreground">
          围标串标风险分析分为三步：上传材料、识别关联组、导出报告。可以跟随引导逐页了解，也可以直接进入系统。
        </p>

        <ol class="mx-auto mt-6 grid max-w-[440px] gap-3 text-left">
          <li v-for="(step, index) in STEPS" :key="step.title" class="flex items-start gap-3 rounded-panel border border-border bg-muted/50 p-3.5">
            <span class="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md bg-primary-soft text-primary">
              <component :is="step.icon" :size="17" :stroke-width="1.75" aria-hidden="true" />
            </span>
            <span class="min-w-0">
              <span class="block text-sm font-medium text-foreground">{{ index + 1 }}. {{ step.title }}</span>
              <span class="mt-0.5 block text-xs leading-[1.6] text-muted-foreground">{{ step.desc }}</span>
            </span>
          </li>
        </ol>

        <div class="mt-6 flex flex-wrap items-center justify-center gap-2.5">
          <Button size="lg" @click="startTour">开始三步引导</Button>
          <Button size="lg" variant="ghost" class="text-muted-foreground hover:bg-muted hover:text-foreground" @click="goOverview">
            直接进入系统
          </Button>
        </div>
      </div>
    </section>
  </div>
</template>
