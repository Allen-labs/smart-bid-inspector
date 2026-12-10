<script setup lang="ts">
/**
 * 工作记录列表：每条是「哪条线索、模型给了什么意见、最终等级怎么定」。
 * 点一条展开模型给的理由与融合决定；点项目名去那个项目的分析页。
 * 记录来自 /api/assistant/judgements，统计数与筛选由上面的统计块带来。
 */
import { ChevronDown, ChevronRight, Search, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'

import GradeBadge from '@/components/common/GradeBadge.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Pagination } from '@/components/ui/pagination'
import type { JudgementRecord, ModelOpinion } from '@/lib/types/agent'

import type { OpinionFilter } from './JudgementStats.vue'

const props = defineProps<{
  records: JudgementRecord[]
  /** 由统计数带过来的筛选：全部 / 某种模型意见 / 转人工确认 */
  filter: OpinionFilter
}>()
const emit = defineEmits<{ 'update:filter': [value: OpinionFilter]; openProject: [projectId: string] }>()

const keyword = ref('')
const expandedId = ref<string | null>(null)

/** 模型意见的颜色与图例一致：支持青绿、推翻红、存疑琥珀 */
const OPINION_TONE: Record<ModelOpinion, string> = {
  支持: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  推翻: 'border-grade-high-border bg-grade-high-bg text-grade-high',
  存疑: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
}

const FILTER_LABEL: Record<OpinionFilter, string> = {
  all: '全部记录',
  支持: '模型支持的记录',
  推翻: '模型推翻的记录',
  存疑: '模型存疑的记录',
  manual: '转人工确认的记录',
}

/** 规则强度只说业务叫法：强规则 / 弱信号，不出现编号 */
const strengthLabel = (item: JudgementRecord): string => (item.rule_strength === 'strong' ? '强规则' : '弱信号')

const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  return [...props.records]
    .filter((item) => {
      if (props.filter === 'manual' && item.consistent) return false
      if (props.filter !== 'all' && props.filter !== 'manual' && item.model_opinion !== props.filter) return false
      if (q && !item.title.toLowerCase().includes(q) && !item.project_name.toLowerCase().includes(q)) return false
      return true
    })
    .sort((a, b) => b.at.localeCompare(a.at))
})

const PAGE_SIZE = 12
const page = ref(1)
const paged = computed(() => filtered.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE))
watch([() => props.filter, keyword], () => {
  page.value = 1
})

const hasActiveFilters = computed(() => props.filter !== 'all' || keyword.value.trim() !== '')

function resetFilters() {
  keyword.value = ''
  emit('update:filter', 'all')
}

const shortTime = (at: string): string => {
  const date = new Date(at)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** 模型给了几分把握：0 到 1，展示成百分比；没有就不显示 */
const confidenceLabel = (item: JudgementRecord): string =>
  item.model_confidence == null ? '' : `模型把握 ${Math.round(item.model_confidence * 100)}%`
</script>

<template>
  <div>
    <!-- 筛选条 -->
    <div class="flex flex-wrap items-center justify-between gap-2 border-y border-border bg-muted/30 px-4 py-2.5">
      <div class="relative w-full sm:w-56">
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
      <div class="flex items-center gap-2">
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

    <!-- 空态：如实说这里还没有东西 -->
    <div v-if="filtered.length === 0" class="px-6 py-10 text-center">
      <template v-if="hasActiveFilters">
        <p class="text-sm font-medium text-foreground">没有符合条件{{ filter === 'all' ? '的记录' : FILTER_LABEL[filter] }}</p>
        <p class="mt-1 text-xs text-muted-foreground">可更换关键词或清除筛选后查看全部记录。</p>
        <Button size="sm" variant="outline" class="mt-3" @click="resetFilters">清除筛选</Button>
      </template>
      <template v-else>
        <p class="text-sm font-medium text-foreground">暂无送交模型的线索</p>
        <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">在项目页发起分析后，模型对每条线索的意见将记录在此。</p>
      </template>
    </div>

    <!-- 记录列表 -->
    <ul v-else class="divide-y divide-border">
      <li v-for="item in paged" :key="item.id">
        <button
          type="button"
          class="w-full px-4 py-3 text-left transition-colors"
          :class="expandedId === item.id ? 'bg-primary-soft/40' : 'hover:bg-muted/50'"
          :aria-expanded="expandedId === item.id"
          @click="expandedId = expandedId === item.id ? null : item.id"
        >
          <!-- 项目与时间 -->
          <span class="flex items-center justify-between gap-2">
            <span
              role="button"
              tabindex="0"
              class="min-w-0 max-w-[70%] truncate text-[13px] font-medium text-foreground hover:text-primary hover:underline"
              :title="`去「${item.project_name}」的分析页`"
              @click.stop="emit('openProject', item.project_id)"
              @keydown.enter.stop="emit('openProject', item.project_id)"
              @keydown.space.stop.prevent="emit('openProject', item.project_id)"
            >
              {{ item.project_name }}
            </span>
            <span class="num shrink-0 text-xs text-muted-foreground">{{ shortTime(item.at) }}</span>
          </span>

          <!-- 线索标题 -->
          <span class="mt-1 flex items-start gap-1">
            <component
              :is="expandedId === item.id ? ChevronDown : ChevronRight"
              class="mt-0.5 size-3.5 shrink-0 text-muted-foreground"
              :stroke-width="1.75"
              aria-hidden="true"
            />
            <span class="line-clamp-2 text-[13px] leading-snug text-foreground">{{ item.title }}</span>
          </span>

          <!-- 特征、强度、模型意见、最终等级 -->
          <span class="mt-2 flex flex-wrap items-center gap-1.5">
            <span class="inline-flex shrink-0 items-center rounded-full border border-border bg-muted px-2 py-0.5 text-xs text-muted-foreground">
              {{ item.category_name || '其他特征' }}
            </span>
            <span class="inline-flex shrink-0 items-center rounded-full border border-border bg-muted px-2 py-0.5 text-xs text-muted-foreground">
              {{ strengthLabel(item) }}
            </span>
            <span
              v-if="item.model_opinion"
              class="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium"
              :class="[OPINION_TONE[item.model_opinion], !item.consistent ? 'border-dashed opacity-80' : '']"
            >
              <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
              {{ item.model_opinion }}
            </span>
            <span v-else class="shrink-0 text-xs text-muted-foreground">未给意见</span>
            <GradeBadge :grade="item.final_grade" />
            <span
              v-if="!item.consistent"
              class="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-dashed border-grade-pending-border bg-grade-pending-bg px-2 py-0.5 text-xs text-grade-pending"
            >
              转人工确认
            </span>
          </span>
        </button>

        <!-- 展开：模型给的理由与融合决定 -->
        <div v-if="expandedId === item.id" class="border-t border-border bg-muted/40 px-4 py-3">
          <div class="flex items-start gap-3">
            <span class="mt-0.5 shrink-0 rounded-sm bg-gold-soft px-1.5 py-0.5 text-[12px] font-medium whitespace-nowrap text-gold-strong">
              {{ item.stage_name }} · 模型意见
            </span>
            <div class="min-w-0">
              <p class="text-[13px] leading-[1.7] text-foreground">{{ item.reason || '模型这次没有留下理由。' }}</p>
              <p class="mt-1.5 text-xs leading-[1.7] text-muted-foreground">
                最终等级{{ item.final_grade }}
                <template v-if="item.decision">；融合决定：{{ item.decision }}</template>
                <template v-if="confidenceLabel(item)">；{{ confidenceLabel(item) }}</template>
                <template v-if="!item.consistent">；结论与理由不一致，不采用标签</template>
              </p>
            </div>
          </div>
        </div>
      </li>
    </ul>
    <div v-if="filtered.length > PAGE_SIZE" class="border-t border-border px-4 py-3">
      <Pagination :page="page" :page-size="PAGE_SIZE" :total="filtered.length" class="text-xs" @change="(value) => (page = value)" />
    </div>
  </div>
</template>
