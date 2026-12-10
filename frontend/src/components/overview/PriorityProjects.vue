<script setup lang="ts">
/**
 * 需要优先处理的项目：标中结论为重点核查、疑似异常，或标前结论为重点关注的项目，从重到轻。
 * 一行说清两个阶段各自的结论与线索数；点一条进那个项目的分析页。
 * 没有这样的项目时如实说明，不拿一般关注的项目来凑数。
 */
import { ChevronRight, ShieldCheck } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import GradePill from '@/components/common/GradePill.vue'
import type { OverviewProjectRow } from '@/lib/types/overview'

const props = defineProps<{ projects: OverviewProjectRow[] }>()

/** 两套等级放在一把尺子上排：重点核查最重，其次是标前的重点关注 */
const RANK: Record<string, number> = { 重点核查: 0, 重点关注: 1, 疑似异常: 2, 疑似风险: 3 }
const rankOf = (grade: string | null | undefined): number => (grade && grade in RANK ? RANK[grade]! : 99)

const rows = computed(() =>
  props.projects
    .filter((project) => project.status !== 'running')
    .map((project) => ({ ...project, pre: project.pre_finding_count ?? 0, rank: Math.min(rankOf(project.grade), rankOf(project.pre_grade)) }))
    .filter((project) => project.rank < 99)
    .sort((a, b) => a.rank - b.rank || b.clue_count + b.pre - (a.clue_count + a.pre)),
)

const SHOWN = 6
const visible = computed(() => rows.value.slice(0, SHOWN))
</script>

<template>
  <div v-if="rows.length" class="flex h-full flex-col" data-overview-priority>
    <p class="text-[13px] leading-[1.7] text-muted-foreground">
      共 <span class="num font-medium text-foreground">{{ rows.length }}</span> 个项目的结论需要优先处理。
    </p>
    <ul class="mt-2 flex flex-1 flex-col justify-start">
      <li v-for="project in visible" :key="project.id" class="border-b border-border/60 last:border-0">
        <RouterLink
          :to="`/projects/${project.id}/analysis`"
          class="-mx-2 flex items-center gap-3 rounded-sm px-2 py-2.5 transition-colors duration-150 hover:bg-muted"
        >
          <GradePill :grade="project.rank === rankOf(project.grade) ? project.grade : project.pre_grade" />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[13px] font-medium text-foreground" :title="project.name">{{ project.name }}</span>
            <span class="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
              <span class="num">标中线索 {{ project.clue_count }}</span>
              <span aria-hidden="true">·</span>
              <span class="num">标前条款 {{ project.pre }}</span>
              <template v-if="project.pending_count">
                <span aria-hidden="true">·</span>
                <span class="num text-grade-suspect">待复核 {{ project.pending_count }}</span>
              </template>
            </span>
          </span>
          <ChevronRight class="size-4 shrink-0 text-line-strong" :stroke-width="1.75" aria-hidden="true" />
        </RouterLink>
      </li>
    </ul>
    <RouterLink
      to="/projects"
      class="mt-auto flex items-center justify-between gap-2 border-t border-border pt-3 text-xs font-medium text-primary transition-colors duration-150 hover:text-primary/80"
    >
      查看全部项目
      <ChevronRight class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
    </RouterLink>
  </div>

  <div v-else class="flex h-full flex-col items-start justify-center gap-2.5 py-2">
    <span class="flex size-10 items-center justify-center rounded-full bg-grade-ok-bg text-grade-ok">
      <ShieldCheck :size="20" :stroke-width="1.75" aria-hidden="true" />
    </span>
    <p class="text-sm font-medium text-foreground">没有需要优先处理的项目</p>
    <p class="text-[13px] leading-[1.7] text-muted-foreground">各项目最近一次分析的结论都是一般关注或未发现异常。</p>
  </div>
</template>
