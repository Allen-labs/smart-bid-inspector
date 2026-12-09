<script setup lang="ts">
/**
 * 研判记录：每条线索的规则等级、模型意见、最终等级三列并排，看得出一不一致。
 * 点行展开模型给的理由；点项目名去那个项目的分析页。
 */
import { ChevronDown, ChevronRight, Search, X } from '@lucide/vue'
import { computed, ref } from 'vue'

import GradeBadge from '@/components/common/GradeBadge.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { CATEGORY_NAME, gradeRank } from '@/lib/grades'
import type { JudgementRecord, ModelOpinion } from '@/lib/types/agent'

import type { OpinionFilter } from './JudgementStats.vue'

const props = defineProps<{
  records: JudgementRecord[]
  /** 由统计数带过来的筛选：全部 / 某种模型意见 / 转人工确认 */
  filter: OpinionFilter
}>()
const emit = defineEmits<{ 'update:filter': [value: OpinionFilter]; openProject: [projectId: string] }>()

const keyword = ref('')
const project = ref('')
const expandedId = ref<string | null>(null)

/** 项目目录，供筛选下拉用 */
const projects = computed(() => {
  const seen = new Map<string, string>()
  for (const item of props.records) seen.set(item.project_id, item.project_name)
  return [...seen.entries()].map(([id, name]) => ({ id, name }))
})

/** 一致性：标签与理由不一致转人工确认；一致时看最终等级是否比规则等级轻（强规则只降一级） */
function relationOf(item: JudgementRecord) {
  if (!item.consistent)
    return { label: '转人工确认', tone: 'border-grade-high-border bg-grade-high-bg text-grade-high', dot: true }
  if (gradeRank(item.final_grade) > gradeRank(item.rule_grade))
    return { label: '降了一级', tone: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect', dot: true }
  return { label: '一致', tone: 'border-border bg-muted text-muted-foreground', dot: false }
}

const OPINION_TONE: Record<ModelOpinion, string> = {
  支持: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  推翻: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  存疑: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending',
}

const FILTER_LABEL: Record<OpinionFilter, string> = {
  all: '全部记录',
  支持: '模型支持的记录',
  推翻: '模型推翻的记录',
  存疑: '模型存疑的记录',
  manual: '转人工确认的记录',
}

const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  return [...props.records]
    .filter((item) => {
      if (props.filter === 'manual' && item.consistent) return false
      if (props.filter !== 'all' && props.filter !== 'manual' && item.model_opinion !== props.filter) return false
      if (project.value && item.project_id !== project.value) return false
      if (q && !item.clue_title.toLowerCase().includes(q) && !item.project_name.toLowerCase().includes(q)) return false
      return true
    })
    .sort((a, b) => b.at.localeCompare(a.at))
})

const hasActiveFilters = computed(() => props.filter !== 'all' || project.value !== '' || keyword.value.trim() !== '')

function resetFilters() {
  keyword.value = ''
  project.value = ''
  emit('update:filter', 'all')
}

const timeOf = (at: string) => at.replace('T', ' ').slice(0, 16)
</script>

<template>
  <!-- 筛选条 -->
  <div class="flex flex-wrap items-center justify-between gap-3 border-y border-border bg-muted/30 px-5 py-3">
    <div class="relative w-full sm:w-72">
      <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" :stroke-width="1.75" />
      <Input v-model="keyword" type="search" placeholder="按线索或项目搜索" class="h-8 pr-8 pl-8 text-xs" aria-label="按线索或项目搜索" />
      <button
        v-if="keyword"
        type="button"
        class="absolute top-1/2 right-2 -translate-y-1/2 rounded-sm p-0.5 text-muted-foreground hover:text-foreground"
        aria-label="清空搜索"
        @click="keyword = ''"
      >
        <X :size="14" :stroke-width="1.75" />
      </button>
    </div>

    <div class="flex flex-wrap items-center gap-2">
      <label class="flex items-center gap-1.5 text-xs text-muted-foreground">
        项目
        <select
          v-model="project"
          class="h-8 rounded-sm border border-input bg-card px-2 text-xs text-foreground outline-none"
          aria-label="按项目筛选"
        >
          <option value="">全部</option>
          <option v-for="item in projects" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <span
        v-if="filter !== 'all'"
        class="inline-flex items-center gap-1.5 rounded-full border border-primary/30 bg-primary-soft px-2.5 py-1 text-xs text-primary"
      >
        {{ FILTER_LABEL[filter] }}
        <button
          type="button"
          class="rounded-full p-0.5 hover:bg-primary/10"
          :aria-label="`取消${FILTER_LABEL[filter]}`"
          @click="emit('update:filter', 'all')"
        >
          <X :size="12" :stroke-width="1.75" />
        </button>
      </span>
      <Button v-if="hasActiveFilters" size="xs" variant="outline" @click="resetFilters">重置</Button>
    </div>
  </div>

  <!-- 空态 -->
  <div v-if="filtered.length === 0" class="px-6 py-10 text-center">
    <p class="text-sm font-medium text-foreground">没有符合条件{{ filter === 'all' ? '的记录' : FILTER_LABEL[filter] }}</p>
    <p class="mt-1 text-xs text-muted-foreground">换一个关键词或清除筛选，再看全部记录。</p>
    <Button v-if="hasActiveFilters" size="sm" variant="outline" class="mt-3" @click="resetFilters">清除筛选</Button>
  </div>

  <!-- 表格 -->
  <div v-else class="overflow-x-auto">
    <table class="w-full border-collapse text-left text-sm">
      <thead>
        <tr class="border-b border-border bg-muted/50 text-xs font-medium text-muted-foreground">
          <th class="w-32 px-5 py-2.5">时间</th>
          <th class="min-w-[180px] px-3 py-2.5">项目</th>
          <th class="min-w-[220px] px-3 py-2.5">线索</th>
          <th class="w-24 px-3 py-2.5">特征</th>
          <th class="w-28 px-3 py-2.5">规则等级</th>
          <th class="w-24 px-3 py-2.5">模型意见</th>
          <th class="w-28 px-3 py-2.5">最终等级</th>
          <th class="w-32 pr-5 py-2.5">一致性</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="item in filtered" :key="item.id">
          <tr
            tabindex="0"
            class="cursor-pointer border-b border-border transition-colors hover:bg-muted/50 focus-visible:bg-primary-soft/40 focus-visible:outline-none"
            :class="[expandedId === item.id ? 'bg-primary-soft/40' : '', !item.consistent ? 'bg-grade-high-bg/40' : '']"
            :aria-expanded="expandedId === item.id"
            @click="expandedId = expandedId === item.id ? null : item.id"
            @keydown.enter.prevent="expandedId = expandedId === item.id ? null : item.id"
            @keydown.space.prevent="expandedId = expandedId === item.id ? null : item.id"
          >
            <td class="num px-5 py-2.5 align-middle text-xs whitespace-nowrap text-muted-foreground">{{ timeOf(item.at) }}</td>
            <td class="max-w-[220px] px-3 py-2.5 align-middle" @click.stop>
              <button
                type="button"
                class="block max-w-full truncate text-left text-[13px] font-medium text-foreground hover:text-primary hover:underline"
                :title="`去「${item.project_name}」的分析页`"
                @click="emit('openProject', item.project_id)"
              >
                {{ item.project_name }}
              </button>
            </td>
            <td class="px-3 py-2.5 align-middle">
              <div class="flex items-center gap-1.5">
                <component
                  :is="expandedId === item.id ? ChevronDown : ChevronRight"
                  class="size-3.5 shrink-0 text-muted-foreground"
                  :stroke-width="1.75"
                  aria-hidden="true"
                />
                <span class="line-clamp-2 text-[13px] leading-snug text-foreground">{{ item.clue_title }}</span>
              </div>
            </td>
            <td class="px-3 py-2.5 align-middle text-xs text-muted-foreground">{{ CATEGORY_NAME[item.category] }}</td>
            <td class="whitespace-nowrap px-3 py-2.5 align-middle"><GradeBadge :grade="item.rule_grade" /></td>
            <td class="px-3 py-2.5 align-middle">
              <span
                v-if="item.model_opinion"
                class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium"
                :class="[OPINION_TONE[item.model_opinion], !item.consistent ? 'border-dashed opacity-80' : '']"
              >
                <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                {{ item.model_opinion }}
              </span>
              <span v-else class="text-xs text-muted-foreground">未给意见</span>
            </td>
            <td class="whitespace-nowrap px-3 py-2.5 align-middle"><GradeBadge :grade="item.final_grade" /></td>
            <td class="py-2.5 pr-5 align-middle">
              <span
                class="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap"
                :class="relationOf(item).tone"
              >
                <span v-if="relationOf(item).dot" class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                {{ relationOf(item).label }}
              </span>
            </td>
          </tr>

          <!-- 展开行：模型给的理由 -->
          <tr v-if="expandedId === item.id" :key="`${item.id}-detail`" class="border-b border-border bg-muted/40">
            <td colspan="8" class="px-5 py-4">
              <div class="flex items-start gap-3">
                <span class="mt-0.5 shrink-0 rounded-sm bg-primary-soft px-1.5 py-0.5 text-[12px] font-medium whitespace-nowrap text-primary">模型理由</span>
                <div class="min-w-0">
                  <p class="max-w-[880px] text-[13px] leading-[1.7] text-foreground">{{ item.reason }}</p>
                  <p class="mt-1.5 text-xs text-muted-foreground">
                    规则等级{{ item.rule_grade }}
                    <template v-if="item.final_grade !== item.rule_grade">，最终等级{{ item.final_grade }}——强规则命中时模型反对只降一级</template>
                    <template v-else>，最终等级沿用规则等级</template>
                    <template v-if="!item.consistent">；结论标签与理由不一致，不采用标签</template>
                  </p>
                </div>
              </div>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>
