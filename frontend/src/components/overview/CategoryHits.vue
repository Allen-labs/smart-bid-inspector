<script setup lang="ts">
/**
 * 九类特征命中：条长是这一类命中的线索数（主色条，悬停有说明）；
 * 这一类还没分析的项目数用另一种标记——虚线小标签，不与线索数混用一把尺子。
 * 接口按命中数从多到少给顺序，这里原样排，不重排。
 */
import { computed, onMounted, ref } from 'vue'

import type { OverviewCategory, OverviewTopRule } from '@/lib/types/overview'

const props = defineProps<{ categories: OverviewCategory[]; topRules?: OverviewTopRule[] }>()

const top = computed(() => Math.max(1, ...props.categories.map((row) => row.hits)))
const widthOf = (hits: number) => `${Math.max(hits ? 6 : 0, Math.round((hits / top.value) * 100))}%`
/** 悬停的一句话：命中多少、还有几个项目没查这一类 */
const hintOf = (row: OverviewCategory) =>
  row.unanalysed_projects
    ? `${row.name}：命中 ${row.hits} 条线索；另有 ${row.unanalysed_projects} 个项目这一类还没分析`
    : `${row.name}：命中 ${row.hits} 条线索`

// 进入时条形依次长出来
const grown = ref(false)
onMounted(() => {
  requestAnimationFrame(() => {
    grown.value = true
  })
})
</script>

<template>
  <div class="flex flex-col">
    <ul class="flex flex-col gap-1" data-overview-categories>
      <li v-for="(row, index) in categories" :key="row.key">
        <div
          class="grid grid-cols-[104px_1fr_auto] items-center gap-3 rounded-sm px-2 py-1"
          :title="hintOf(row)"
        >
          <span class="truncate text-[13px] text-foreground">{{ row.name }}</span>
          <span class="relative block h-4">
            <span
              class="absolute inset-y-0.5 left-0 rounded-xs bg-primary transition-[width] duration-700"
              :style="{ width: grown ? widthOf(row.hits) : '0%', transitionDelay: `${index * 40}ms` }"
            />
            <span class="pointer-events-none absolute inset-0" aria-hidden="true">
              <i v-for="tick in [25, 50, 75]" :key="tick" class="absolute inset-y-0 w-px bg-border/70" :style="{ left: `${tick}%` }" />
            </span>
          </span>
          <span class="flex min-w-0 items-center justify-end gap-2">
            <span
              v-if="row.unanalysed_projects"
              class="shrink-0 rounded-full border border-dashed border-line-strong px-1.5 py-px text-xs leading-[1.4] text-muted-foreground"
            >
              <span class="num">{{ row.unanalysed_projects }}</span> 项未分析
            </span>
            <span class="num w-7 text-right text-[13px] font-medium tabular-nums" :class="row.hits ? 'text-foreground' : 'text-muted-foreground'">
              {{ row.hits }}
            </span>
          </span>
        </div>
      </li>
    </ul>

    <p class="mt-3 border-t border-border pt-3 text-xs text-foreground-3">
      条长是命中的线索数；虚线标记是这一类还没分析的项目数
    </p>

    <!-- 命中最多的线索：只说特征名与次数，编号不进界面 -->
    <div v-if="topRules && topRules.length" class="mt-3 border-t border-border pt-3">
      <p class="text-xs font-medium text-muted-foreground">命中最多的线索</p>
      <ul class="mt-2 flex flex-col gap-1">
        <li v-for="rule in topRules" :key="rule.rule_id" class="flex items-baseline gap-3 rounded-sm px-2 py-1 hover:bg-muted/60" :title="rule.title">
          <span class="min-w-0 flex-1 truncate text-[13px] text-foreground">{{ rule.title }}</span>
          <span class="num shrink-0 text-[13px] tabular-nums text-muted-foreground">
            <span class="font-medium text-foreground">{{ rule.count }}</span> 次
          </span>
        </li>
      </ul>
    </div>
  </div>
</template>
