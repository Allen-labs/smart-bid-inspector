<script setup lang="ts">
/**
 * 总览的重点项目卡：只列风险最重的三个，按等级从重到轻排。
 * 六个项目全铺出来会把下面九类分布压走一屏，也不分轻重，所以这里只给最需要看的几张，
 * 其余走右上角“全部项目”。每张：等级环、等级标签、项目名、行业与采购方式、最硬的证据，
 * 底部一行：几个关联组 · 几家投标人 · 最近分析时间。整卡可点，去那个项目的分析页。
 */
import { ArrowRight } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import GradeBadge from '@/components/common/GradeBadge.vue'
import GradeMeter from '@/components/viz/GradeMeter.vue'
import RelationGraphView from '@/components/viz/RelationGraph.vue'
import { GRADE_INFO, PROJECT_STATUS, gradeRank, industryName } from '@/lib/grades'
import type { ProjectCard, ProjectStatus, RelationGraph } from '@/lib/types/analysis'

type OverviewProject = ProjectCard & { graph: RelationGraph | null }

const props = defineProps<{ projects: OverviewProject[] }>()

/** 一屏只放三个：等级最重的排前面，没有等级的排最后 */
const SHOWN = 3
const shown = computed(() => [...props.projects].sort((a, b) => gradeRank(a.grade) - gradeRank(b.grade)).slice(0, SHOWN))
const rest = computed(() => Math.max(0, props.projects.length - shown.value.length))

// 状态不是“已完成”时带状态标签，颜色、圆点、文字三重编码
const STATUS_TONE: Record<ProjectStatus, string> = {
  running: 'border-primary/30 bg-primary-soft text-primary',
  reviewing: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  missing_data: 'border-grade-watch-border bg-grade-watch-bg text-grade-watch',
  preparing: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
  done: '',
}

/** 没有最硬证据时的一行：按等级说明，或等分析完成 */
function evidenceLine(project: OverviewProject): string {
  if (project.hardest_evidence) return project.hardest_evidence
  return project.grade ? GRADE_INFO[project.grade].brief : '分析完成后在这里给出结论'
}

/** 卡片底部的时间：2026-12-08 14:30 */
const shortTime = (iso: string | null): string => {
  if (!iso) return '还没有分析'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
</script>

<template>
  <section>
    <header class="mb-3 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
      <div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 class="text-[15px] font-semibold text-foreground">重点项目</h2>
        <p class="text-[12px] text-muted-foreground">
          按风险等级从重到轻，只列前 {{ shown.length }} 个
          <template v-if="rest">，另有 {{ rest }} 个在项目列表里</template>
        </p>
      </div>
      <RouterLink
        to="/projects"
        class="inline-flex items-center gap-1 text-[12px] text-primary transition-colors hover:text-primary/80"
      >
        全部 {{ projects.length }} 个项目
        <ArrowRight :size="12" :stroke-width="1.75" aria-hidden="true" />
      </RouterLink>
    </header>

    <div class="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
      <RouterLink
        v-for="project in shown"
        :key="project.id"
        :to="`/projects/${project.id}/analysis`"
        class="panel panel-link flex flex-col p-5"
        :title="`打开「${project.name}」的分析`"
      >
        <div class="flex items-center justify-between gap-3">
          <div class="flex min-w-0 items-center gap-2.5">
            <GradeBadge :grade="project.grade" />
            <GradeMeter :grade="project.grade" />
          </div>
          <span
            v-if="project.status !== 'done'"
            :class="[
              'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium',
              STATUS_TONE[project.status],
            ]"
          >
            <span class="size-1.5 rounded-full bg-current" :class="project.status === 'running' ? 'animate-pulse' : ''" aria-hidden="true" />
            {{ PROJECT_STATUS[project.status] }}
          </span>
        </div>
        <h3 class="mt-3 line-clamp-2 text-[15px] leading-snug font-semibold text-foreground" :title="project.name">{{ project.name }}</h3>
        <p class="mt-1 truncate text-xs text-muted-foreground">{{ industryName(project.industry) }} · {{ project.procurement_mode }}</p>

        <p class="mt-3 line-clamp-2 min-h-[42px] text-[13px] leading-[1.6] text-foreground">{{ evidenceLine(project) }}</p>

        <div v-if="project.graph && project.graph.edges.length" class="mt-3 h-[92px] overflow-hidden rounded-sm">
          <RelationGraphView :graph="project.graph" compact :height="92" :reveal="1" />
        </div>

        <p class="mt-auto border-t border-border pt-3 text-xs text-foreground-3">
          <span class="num">{{ project.group_count }}</span> 个关联组
          <span class="mx-1.5" aria-hidden="true">·</span>
          <span class="num">{{ project.bidder_count }}</span> 家投标人
          <span class="mx-1.5" aria-hidden="true">·</span>
          最近分析 <span class="num">{{ shortTime(project.last_analysis_at) }}</span>
        </p>
      </RouterLink>
    </div>
  </section>
</template>
