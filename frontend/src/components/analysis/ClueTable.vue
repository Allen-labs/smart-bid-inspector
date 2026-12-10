<script setup lang="ts">
/**
 * 线索清单：这一次分析的全部线索，按特征点筛选，按等级从重到轻。
 * 一行一条：特征、线索、涉及投标人、等级、模型意见、复核状态；点一行打开它所在的关联组并定位到这条线索。
 * 每页十条，线索多的时候页面不会被拖长。
 */
import { ChevronRight, Gavel } from '@lucide/vue'
import { computed, ref, watch } from 'vue'

import GradeBadge from '@/components/common/GradeBadge.vue'
import { Pagination } from '@/components/ui/pagination'
import { CATEGORY_NAME, gradeRank, REVIEW_LABEL } from '@/lib/grades'
import { shortNames } from '@/lib/names'
import type { Clue, ModelOpinion } from '@/lib/types/analysis'

const props = defineProps<{ clues: Clue[] }>()
const emit = defineEmits<{ open: [clueId: string] }>()

const PAGE_SIZE = 10
const page = ref(1)
watch(
  () => props.clues,
  () => {
    page.value = 1
  },
)

/** 涉及的投标人一律用短名；全称放在悬停提示里 */
const shortOf = computed(() => {
  const nodes = new Map<string, string>()
  for (const clue of props.clues) {
    for (const item of clue.evidence) {
      if (item.bidder_id && item.bidder_name && !nodes.has(item.bidder_id)) nodes.set(item.bidder_id, item.bidder_name)
    }
  }
  return shortNames([...nodes.entries()].map(([id, label]) => ({ id, label })))
})

const OPINION_DOT: Record<ModelOpinion, string> = { 支持: 'bg-grade-ok-solid', 推翻: 'bg-grade-high-solid', 存疑: 'bg-grade-suspect-solid' }

const REVIEW_TONE: Record<string, string> = {
  pending: 'text-muted-foreground',
  confirmed: 'text-grade-ok',
  excluded: 'text-grade-pending',
  to_verify: 'text-grade-suspect',
}

const rows = computed(() =>
  [...props.clues]
    .map((clue) => {
      const names = [...new Set(clue.evidence.map((item) => item.bidder_id).filter((id): id is string => Boolean(id)))]
      const full = [...new Set(clue.evidence.map((item) => item.bidder_name).filter((name): name is string => Boolean(name)))]
      // 标题里带的全称公司名在“涉及投标人”一列已有：清单里去掉括注，只留一句话说清事实
      const title = clue.title.replace(/（[^（）]*）\s*$/, '').trim() || clue.title
      return { clue, title, short: names.map((id) => shortOf.value[id] ?? id).join('、'), full: full.join('、') }
    })
    .sort((a, b) => gradeRank(a.clue.grade) - gradeRank(b.clue.grade) || Number(b.clue.weight === 'statutory') - Number(a.clue.weight === 'statutory')),
)

const paged = computed(() => rows.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE))
</script>

<template>
  <div class="flex flex-col gap-3" data-clue-table>
    <div class="overflow-x-auto">
      <table class="w-full min-w-[640px] text-left">
        <thead>
          <tr class="border-b border-border text-xs font-medium text-muted-foreground">
            <th class="w-[96px] pb-2 pr-3 font-medium">特征</th>
            <th class="pb-2 pr-3 font-medium">线索</th>
            <th class="w-[180px] pb-2 pr-3 font-medium">涉及投标人</th>
            <th class="w-[88px] pb-2 pr-3 font-medium">等级</th>
            <th class="w-[72px] pb-2 font-medium">复核</th>
            <th class="w-6 pb-2" aria-hidden="true" />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in paged"
            :key="row.clue.id"
            class="group cursor-pointer border-b border-border/60 transition-colors duration-150 last:border-0 hover:bg-muted/60"
            @click="emit('open', row.clue.id)"
          >
            <td class="py-2.5 pr-3 align-top text-[12.5px] whitespace-nowrap text-muted-foreground">{{ CATEGORY_NAME[row.clue.category] }}</td>
            <td class="py-2.5 pr-3 align-top">
              <span class="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span class="text-[13.5px] font-medium text-foreground group-hover:text-primary">{{ row.title }}</span>
                <span v-if="row.clue.weight === 'statutory'" class="inline-flex items-center gap-1 text-[11px] font-medium whitespace-nowrap text-grade-high">
                  <Gavel :size="11" :stroke-width="1.75" aria-hidden="true" />
                  法定情形
                </span>
                <span v-if="row.clue.model_opinion" class="inline-flex items-center gap-1 text-[11px] whitespace-nowrap text-muted-foreground" :title="row.clue.model_reason ?? '模型意见'">
                  <span class="size-1.5 rounded-full" :class="OPINION_DOT[row.clue.model_opinion]" aria-hidden="true" />
                  模型意见：{{ row.clue.model_opinion }}
                </span>
              </span>
            </td>
            <td class="max-w-[180px] py-2.5 pr-3 align-top text-[13px] text-muted-foreground" :title="row.full">
              <span class="block truncate">{{ row.short || '—' }}</span>
            </td>
            <td class="py-2.5 pr-3 align-top"><GradeBadge :grade="row.clue.grade" /></td>
            <td class="py-2.5 align-top text-[12.5px] whitespace-nowrap" :class="REVIEW_TONE[row.clue.review.verdict]">{{ REVIEW_LABEL[row.clue.review.verdict] }}</td>
            <td class="py-2.5 align-top">
              <button type="button" class="flex items-center" :aria-label="`查看线索：${row.title}`" @click.stop="emit('open', row.clue.id)">
                <ChevronRight class="size-4 text-line-strong transition-colors duration-150 group-hover:text-primary" :stroke-width="1.75" aria-hidden="true" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <Pagination v-if="rows.length > PAGE_SIZE" :page="page" :page-size="PAGE_SIZE" :total="rows.length" class="text-xs" @change="(value) => (page = value)" />
  </div>
</template>
