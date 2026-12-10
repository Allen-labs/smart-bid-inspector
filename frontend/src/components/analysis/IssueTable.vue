<script setup lang="ts">
/**
 * 问题条款清单（标前）：招标文件分析查出的全部线索，按特征点筛选，从重到轻。
 * 一行一条：特征、问题条款与原文摘录、页码、等级、复核状态；点一行打开这一条的详情。
 * 每页十条，条款多的时候页面不会被拖长。
 */
import { ChevronRight } from '@lucide/vue'
import { computed, ref, watch } from 'vue'

import GradePill from '@/components/common/GradePill.vue'
import { Pagination } from '@/components/ui/pagination'
import { gradeRank, REVIEW_LABEL } from '@/lib/grades'
import { traitOfCategory } from '@/lib/traits'
import type { TenderIssue } from '@/lib/types/analysis'

const props = defineProps<{ issues: TenderIssue[] }>()
const emit = defineEmits<{ open: [issueId: string] }>()

const PAGE_SIZE = 10
const page = ref(1)
watch(
  () => props.issues,
  () => {
    page.value = 1
  },
)

const REVIEW_TONE: Record<string, string> = {
  pending: 'text-muted-foreground',
  confirmed: 'text-grade-ok',
  excluded: 'text-grade-pending',
  to_verify: 'text-grade-suspect',
}

const rows = computed(() =>
  [...props.issues]
    .map((issue) => ({
      issue,
      trait: traitOfCategory(issue.category, 'pre')?.name ?? issue.category,
      quote: issue.clue?.evidence[0]?.quote || issue.quote,
      page: issue.clue?.evidence.find((item) => item.page_no)?.page_no || issue.page_no,
      review: issue.clue?.review.verdict ?? null,
    }))
    .sort((a, b) => gradeRank(a.issue.grade) - gradeRank(b.issue.grade)),
)

const paged = computed(() => rows.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE))
</script>

<template>
  <div class="flex flex-col gap-3" data-issue-table>
    <div class="overflow-x-auto">
      <table class="w-full min-w-[640px] text-left">
        <thead>
          <tr class="border-b border-border text-xs font-medium text-muted-foreground">
            <th class="w-[112px] pb-2 pr-3 font-medium">特征</th>
            <th class="pb-2 pr-3 font-medium">问题条款</th>
            <th class="w-[64px] pb-2 pr-3 font-medium">页码</th>
            <th class="w-[88px] pb-2 pr-3 font-medium">等级</th>
            <th class="w-[72px] pb-2 font-medium">复核</th>
            <th class="w-6 pb-2" aria-hidden="true" />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in paged"
            :key="row.issue.id"
            class="group cursor-pointer border-b border-border/60 transition-colors duration-150 last:border-0 hover:bg-muted/60"
            @click="emit('open', row.issue.id)"
          >
            <td class="py-2.5 pr-3 align-top text-[12.5px] whitespace-nowrap text-muted-foreground">{{ row.trait }}</td>
            <td class="py-2.5 pr-3 align-top">
              <span class="block text-[13.5px] font-medium text-foreground group-hover:text-primary">{{ row.issue.title }}</span>
              <span class="mt-0.5 block max-w-[520px] truncate text-xs leading-5 text-muted-foreground" :title="row.quote">“{{ row.quote }}”</span>
            </td>
            <td class="num py-2.5 pr-3 align-top text-[13px] text-muted-foreground">{{ row.page || '—' }}</td>
            <td class="py-2.5 pr-3 align-top"><GradePill :grade="row.issue.grade" /></td>
            <td class="py-2.5 align-top text-[12.5px] whitespace-nowrap" :class="row.review ? REVIEW_TONE[row.review] : 'text-muted-foreground'">
              {{ row.review ? REVIEW_LABEL[row.review] : '—' }}
            </td>
            <td class="py-2.5 align-top">
              <button type="button" class="flex items-center" :aria-label="`查看问题条款：${row.issue.title}`" @click.stop="emit('open', row.issue.id)">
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
