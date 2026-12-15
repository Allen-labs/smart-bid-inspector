<script setup lang="ts">
/**
 * 二、问题按大类归纳：先给一张汇总图，再按类别展开。
 *
 * 报告最容易犯的毛病是把十几条线索平铺成一张长表，读者看完不知道“主要问题是什么”。
 * 这里先按问题大类统计条数与最高等级，点一项只看这一类，把“归纳”和“下钻”分开：
 * 汇总行回答“集中在哪几类”，展开后才是具体线索。
 */
import { computed, ref } from 'vue'

import GradeBadge from '@/components/common/GradeBadge.vue'
import type { ReportIssue, RiskGrade } from '@/lib/types/analysis'
import { CATEGORY_NAME } from '@/lib/grades'
import { gradeRank } from '@/lib/grades'

const props = defineProps<{ issues: ReportIssue[] }>()

interface CategoryRow {
  code: string
  name: string
  count: number
  grade: RiskGrade
  ratio: number
  groups: string[]
}

/** 按类别聚合：条数、涉及关联组、该类最高等级 */
const rows = computed<CategoryRow[]>(() => {
  const map = new Map<string, { count: number; grades: RiskGrade[]; groups: Set<string> }>()
  for (const issue of props.issues) {
    for (const clue of issue.clues) {
      const key = clue.category
      const entry = map.get(key) ?? { count: 0, grades: [], groups: new Set<string>() }
      entry.count += 1
      entry.grades.push(clue.grade)
      entry.groups.add(issue.bidders.join('、'))
      map.set(key, entry)
    }
  }
  const total = Math.max(1, [...map.values()].reduce((sum, item) => sum + item.count, 0))
  return [...map.entries()]
    .map(([code, item]) => ({
      code,
      name: (CATEGORY_NAME as Record<string, string>)[code] ?? code,
      count: item.count,
      grade: [...item.grades].sort((a, b) => gradeRank(a) - gradeRank(b))[0] ?? '一般关注',
      ratio: item.count / total,
      groups: [...item.groups],
    }))
    .sort((a, b) => b.count - a.count || gradeRank(a.grade) - gradeRank(b.grade))
})

const total = computed(() => rows.value.reduce((sum, row) => sum + row.count, 0))
const active = ref<string | null>(null)
const toggle = (code: string) => {
  active.value = active.value === code ? null : code
}

const visibleIssues = computed(() => {
  if (!active.value) return props.issues
  return props.issues
    .map((issue) => ({ ...issue, clues: issue.clues.filter((clue) => clue.category === active.value) }))
    .filter((issue) => issue.clues.length > 0)
})
</script>

<template>
  <div>
    <!-- 汇总条：一条横向堆叠，长短一眼看出集中在哪类 -->
    <div v-if="total" class="mb-1">
      <div class="flex h-2.5 w-full overflow-hidden rounded-full bg-muted">
        <span
          v-for="(row, index) in rows"
          :key="row.code"
          class="block h-full"
          :style="{ width: `${Math.max(2, row.ratio * 100)}%`, backgroundColor: ['#b02a23', '#a05a05', '#0e6d85', '#0a7950', '#8c99a9'][index % 5] }"
        />
      </div>
      <p class="mt-2 text-[12px] text-muted-foreground">
        共 {{ total }} 条线索，集中在 {{ rows.length }} 类问题。点一类只看这一类。
      </p>
    </div>

    <!-- 类别行：整行可点，展开后高亮 -->
    <ul class="mt-3 divide-y divide-border border-y border-border">
      <li v-for="row in rows" :key="row.code">
        <button
          type="button"
          class="flex w-full items-center gap-3 py-2.5 text-left transition-colors duration-150 hover:bg-muted/60"
          :aria-expanded="active === row.code"
          @click="toggle(row.code)"
        >
          <span
            class="inline-block size-2 shrink-0 rounded-full"
            :class="{
              'bg-grade-high-solid': row.grade === '重点核查',
              'bg-grade-suspect-solid': row.grade === '疑似异常',
              'bg-grade-watch-solid': row.grade === '一般关注',
              'bg-grade-ok-solid': row.grade === '未发现异常',
              'bg-grade-pending-solid': row.grade === '暂无法评级',
            }"
            aria-hidden="true"
          />
          <span class="min-w-0 flex-1 truncate text-[14px] font-medium">{{ row.name }}</span>
          <span class="num shrink-0 text-[14px] font-semibold">{{ row.count }}</span>
          <span class="shrink-0 text-[12px] text-muted-foreground">条</span>
          <GradeBadge :grade="row.grade" />
          <span class="w-4 shrink-0 text-center text-muted-foreground">{{ active === row.code ? '−' : '+' }}</span>
        </button>
        <p v-if="active === row.code" class="pb-2.5 pl-5 text-[12px] text-muted-foreground">
          涉及 {{ row.groups.length }} 个关联组：{{ row.groups.join('；') }}
        </p>
      </li>
    </ul>

    <p v-if="active" class="mt-3 text-[12px] text-muted-foreground">
      当前只看「{{ rows.find((r) => r.code === active)?.name }}」，下方清单同步过滤。
      <button type="button" class="text-primary underline underline-offset-2" @click="active = null">显示全部</button>
    </p>

    <slot :issues="visibleIssues" :filtered="Boolean(active)" />
  </div>
</template>
