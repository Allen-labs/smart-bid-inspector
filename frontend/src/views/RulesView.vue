<script setup lang="ts">
/**
 * 规则库页：回答“系统按什么规则找线索，这条规则现在是什么设置”。
 * 数据全部来自 /api/rules：停用与强度存在后端，下一次分析起生效；命中数来自各项目最近一次分析。
 * 结构：页头（规则包版本）→ 阶段与筛选 → 左类别目录 + 右规则列表（行内展开明细）。
 * 没有维护权限时整页只读；规则包导入走 /api/knowledge/rules/import。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { BookOpen, ChevronDown, ChevronRight, Gavel, Lock, RotateCcw, Search, SlidersHorizontal, Upload } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import MiniBars from '@/components/common/MiniBars.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import Panel from '@/components/common/Panel.vue'
import RuleCategoryOverview from '@/components/rules/RuleCategoryOverview.vue'
import RuleDetailRow from '@/components/rules/RuleDetailRow.vue'
import RulePackImportDialog from '@/components/rules/RulePackImportDialog.vue'
import { ruleGradeClasses, sanitizeRuleText, STAGE_LABEL, STRENGTH_LABEL } from '@/components/rules/ruleLabels'
import { Button } from '@/components/ui/button'
import { Pagination } from '@/components/ui/pagination'
import { Input } from '@/components/ui/input'
import { Segmented, type SegmentOption } from '@/components/ui/segmented'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { useAuth } from '@/composables/useAuth'
import AppShell from '@/layouts/AppShell.vue'
import { ruleLibrarySource } from '@/lib/data'
import type { Rule, RuleStage, RuleStrength } from '@/lib/types/library'

const auth = useAuth()
const route = useRoute()
const queryClient = useQueryClient()
const canMaintain = computed(() => auth.has('rule.maintain'))

/** 规则包的展示名：界面里不出现英文包名 */
const PACK_LABEL: Record<string, string> = {
  'lighting-maintenance': '照明设施养护',
  baseline: '通用',
}
const packLabel = (pack: string): string => PACK_LABEL[pack] ?? '领域'

/* ---------------------------------- 取数 ---------------------------------- */

const libraryQuery = useQuery({
  queryKey: ['rules', 'library'],
  queryFn: () => ruleLibrarySource.getLibrary(),
  retry: false,
})
const library = computed(() => libraryQuery.data.value ?? null)

/** 导入规则包（POST /api/knowledge/rules/import） */
const importOpen = ref(false)

/** 一条规则的启停或强度改动：成功后让规则库重新拉取，界面上立刻看到后端的最新值 */
const updateMutation = useMutation({
  mutationFn: ({ code, input }: { code: string; input: { enabled?: boolean; strength?: RuleStrength } }) =>
    ruleLibrarySource.updateRule(code, input),
  onSuccess: (updated, variables) => {
    if (variables.input.enabled === false) {
      toast.success(`已停用「${sanitizeRuleText(updated.name)}」，下一次分析起不再出这类线索`)
    } else if (variables.input.enabled === true) {
      toast.success(`已启用「${sanitizeRuleText(updated.name)}」，下一次分析起恢复出线索`)
    } else if (variables.input.strength) {
      toast.success(`「${sanitizeRuleText(updated.name)}」已调整为${STRENGTH_LABEL[variables.input.strength]}，下一次分析起生效`)
    }
    void queryClient.invalidateQueries({ queryKey: ['rules', 'library'] })
  },
  onError: (error) => {
    toast.error('保存失败，规则库保留了原设置', { description: error instanceof Error ? error.message : '请重试' })
  },
})

/* ---------------------------------- 筛选 ---------------------------------- */

type StageFilter = 'all' | RuleStage
const stageFilter = ref<StageFilter>('all')
// 从知识库点「这一类的比对规则」跳过来时带 ?category=B1，进来就直接筛好
const selectedCategory = ref(typeof route.query.category === 'string' ? route.query.category : '')
const keyword = ref(typeof route.query.q === 'string' ? route.query.q : '')
const onlyDisabled = ref(false)
const onlyStatutory = ref(false)
const expandedRuleCode = ref<string | null>(null)

const stageOptions = computed<SegmentOption[]>(() => [
  { value: 'all', label: '全部', count: library.value?.total ?? 0 },
  { value: 'pre', label: STAGE_LABEL.pre, count: library.value?.counts.pre ?? 0 },
  { value: 'mid', label: STAGE_LABEL.mid, count: library.value?.counts.mid ?? 0 },
])

const ruleStats = computed<StatBandItem[]>(() => {
  const lib = library.value
  if (!lib) return []
  const statutory = lib.items.filter((rule) => rule.statutory).length
  return [
    { label: '规则总数', value: lib.total, unit: '条', tone: 'primary' },
    { label: '招标文件规则', value: lib.counts.pre, unit: '条' },
    { label: '投标文件规则', value: lib.counts.mid, unit: '条' },
    { label: '已停用', value: lib.counts.disabled, unit: '条', tone: lib.counts.disabled ? 'suspect' : 'muted' },
    { label: '法定情形', value: statutory, unit: '条' },
  ]
})

/** 近期命中前几名：直接看哪些规则最常出线索；全为 0 时退回按类别规则数展示 */
const ruleBars = computed(() => {
  const items = library.value?.items ?? []
  const hit = [...items].filter((rule) => rule.hits > 0).sort((a, b) => b.hits - a.hits).slice(0, 8)
  if (hit.length) {
    return hit.map((rule) => ({
      label: sanitizeRuleText(rule.name),
      value: rule.hits,
      hint: `${rule.code} · 近期命中 ${rule.hits} 条`,
      tone: 'brand' as const,
    }))
  }
  const byCategory = new Map<string, number>()
  for (const rule of items) byCategory.set(rule.category_name, (byCategory.get(rule.category_name) ?? 0) + 1)
  return [...byCategory.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8)
    .map(([name, value]) => ({ label: name, value, hint: `${name}：${value} 条规则`, tone: 'brand' as const }))
})

const filteredRules = computed<Rule[]>(() => {
  const list = library.value?.items ?? []
  const q = keyword.value.trim().toLowerCase()
  return list.filter((rule) => {
    if (stageFilter.value !== 'all' && rule.stage !== stageFilter.value) return false
    if (selectedCategory.value && rule.category !== selectedCategory.value) return false
    if (onlyDisabled.value && rule.enabled) return false
    if (onlyStatutory.value && !rule.statutory) return false
    if (q) {
      const hitCode = rule.code.toLowerCase().includes(q)
      const hitName = sanitizeRuleText(rule.name).toLowerCase().includes(q)
      const hitBasis = sanitizeRuleText(rule.basis).toLowerCase().includes(q)
      if (!hitCode && !hitName && !hitBasis) return false
    }
    return true
  })
})

const PAGE_SIZE = 20
const page = ref(1)
const pagedRules = computed(() => filteredRules.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE))
watch([stageFilter, selectedCategory, keyword, onlyDisabled, onlyStatutory], () => {
  page.value = 1
})

const hasActiveFilters = computed(
  () =>
    stageFilter.value !== 'all' ||
    Boolean(selectedCategory.value) ||
    Boolean(keyword.value.trim()) ||
    onlyDisabled.value ||
    onlyStatutory.value,
)

function resetFilters() {
  stageFilter.value = 'all'
  selectedCategory.value = ''
  keyword.value = ''
  onlyDisabled.value = false
  onlyStatutory.value = false
}

function selectCategory(key: string) {
  // 再点一次同一个类别恢复全部
  selectedCategory.value = selectedCategory.value === key ? '' : key
}

/* ---------------------------------- 左侧类别目录 ---------------------------------- */

/** 选中类别的显示名：从分组里找，找不到就退回代号本身 */
const selectedCategoryName = computed(() => {
  if (!selectedCategory.value) return ''
  for (const group of categoryGroups.value) {
    const item = group.items.find((entry) => entry.category === selectedCategory.value)
    if (item) return item.name
  }
  return selectedCategory.value
})

/** 类别按阶段分组统计：条数与停用数来自规则本身，不另造数据 */
const categoryGroups = computed(() => {
  const items = library.value?.items ?? []
  const stages: Array<{ key: RuleStage; title: string }> = [
    { key: 'pre', title: STAGE_LABEL.pre },
    { key: 'mid', title: STAGE_LABEL.mid },
  ]
  return stages
    .map(({ key, title }) => {
      const rules = items.filter((rule) => rule.stage === key)
      const byCategory = new Map<string, { category: string; name: string; total: number; disabled: number }>()
      for (const rule of rules) {
        const bucket = byCategory.get(rule.category) ?? { category: rule.category, name: rule.category_name, total: 0, disabled: 0 }
        bucket.total += 1
        if (!rule.enabled) bucket.disabled += 1
        byCategory.set(rule.category, bucket)
      }
      return { key, title, items: [...byCategory.values()] }
    })
    .filter((group) => group.items.length > 0)
})

/* ---------------------------------- 行为 ---------------------------------- */

function toggleExpand(code: string) {
  expandedRuleCode.value = expandedRuleCode.value === code ? null : code
}

function onToggleEnabled(rule: Rule, enabled: boolean) {
  if (!canMaintain.value) return
  updateMutation.mutate({ code: rule.code, input: { enabled } })
}

function onSetStrength(rule: Rule, strength: RuleStrength) {
  if (!canMaintain.value || rule.strength === strength) return
  updateMutation.mutate({ code: rule.code, input: { strength } })
}

/** 展开一行时顺带把这一行滚到可见位置，长列表里不会展开到屏幕外 */
function onRowKeydown(event: KeyboardEvent, code: string) {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    toggleExpand(code)
  }
}
</script>

<template>
  <AppShell>
    <div class="space-y-5">
      <PageHeader
        title="规则库"
        :description="library
          ? `招标文件规则 ${library.counts.pre} 条、投标文件规则 ${library.counts.mid} 条；停用与强度在下一次分析起生效`
          : '招标文件规则与投标文件规则的启停与强度；改动在下一次分析起生效'"
      >
        <template #actions>
          <span v-if="library" class="mr-1 hidden items-center gap-1.5 text-xs text-muted-foreground lg:inline-flex" title="当前生效的领域规则包与版本">
            <span class="rounded-sm border border-border bg-card px-1.5 py-0.5">{{ packLabel(library.pack) }}规则包</span>
            <span class="num">版本 {{ library.version }}</span>
          </span>
          <!-- 导入接口要求规则维护权限，没有权限的人不给入口，免得点了才知道不行 -->
          <Button v-if="canMaintain" variant="outline" @click="importOpen = true">
            <Upload :size="15" :stroke-width="1.75" aria-hidden="true" />
            导入规则包
          </Button>
        </template>
      </PageHeader>

      <StatBand v-if="ruleStats.length" :items="ruleStats" />

      <!-- 加载骨架 -->
      <template v-if="libraryQuery.isPending.value">
        <div class="panel p-5 space-y-3">
          <Skeleton class="h-8 w-72" />
          <Skeleton v-for="n in 6" :key="n" class="h-11 w-full" />
        </div>
      </template>

      <!-- 出错重试：规则库没有本地替身，后端连不上就直说 -->
      <ErrorNotice v-else-if="libraryQuery.isError.value" :error="libraryQuery.error.value" @retry="libraryQuery.refetch()" />

      <!-- 正常内容 -->
      <template v-else-if="library">
        <!-- 口径说明：默认折叠一行，需要时展开；内容完整保留，不占首屏 -->
        <details class="panel group px-5 py-3">
          <summary class="flex cursor-pointer list-none items-center gap-2 text-[13px] text-muted-foreground marker:hidden">
            <SlidersHorizontal :size="15" :stroke-width="1.75" class="shrink-0 text-primary" aria-hidden="true" />
            <span class="font-medium text-foreground">判定口径</span>
            <span class="hidden sm:inline">规则逐条执行，命中即出一条线索；停用与强度自下一次分析生效</span>
            <ChevronDown :size="14" :stroke-width="1.75" class="ml-auto shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div class="mt-3 grid gap-3 border-t border-border pt-3 md:grid-cols-2">
            <div class="flex min-w-0 items-start gap-2.5">
              <SlidersHorizontal :size="15" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
              <div class="min-w-0">
                <p class="text-[13px] font-semibold text-foreground">规则库的判定口径</p>
                <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">
                  每条规则都是可执行的比对项：编号、所属特征、等级、判定信号与法规依据。分析时逐条执行，命中即产出一条线索。
                  此处调整的是判定与强度，停用与强度自下一次分析起生效；已出的结论与报告不受影响。
                </p>
              </div>
            </div>
            <div class="flex min-w-0 items-start gap-2.5">
              <BookOpen :size="15" :stroke-width="1.75" class="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
              <div class="min-w-0">
                <p class="text-[13px] font-semibold text-foreground">知识库的依据来源</p>
                <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">
                  法规、案例、手法与术语等供人阅读的材料：规则为何如此设定、依据哪一条法规、类似情形通常如何发现。
                  规则引用这些材料，但规则本身不在知识库中维护。
                </p>
              </div>
            </div>
          </div>
          <RouterLink to="/knowledge" class="mt-2 inline-flex items-center gap-1 text-[13px] text-primary hover:underline">
            去知识库
            <ChevronRight :size="13" :stroke-width="1.75" aria-hidden="true" />
          </RouterLink>
        </details>

        <div class="grid grid-cols-1 gap-5 xl:grid-cols-12">
          <!-- 左：分类目录 -->
          <div class="flex min-w-0 flex-col gap-4 xl:col-span-3">
            <RuleCategoryOverview :groups="categoryGroups" :selected-category="selectedCategory" @select="selectCategory" />
            <Panel :title="library.items.some((rule) => rule.hits > 0) ? '近期命中最多的规则' : '各类别规则数'" description="按条数从多到少">
              <MiniBars :rows="ruleBars" />
            </Panel>
          </div>

          <!-- 右：规则列表 -->
          <div class="min-w-0 xl:col-span-9">
            <Panel
              :title="selectedCategoryName ? `规则列表 · ${selectedCategoryName}` : '规则列表'"
              :description="`当前显示 ${filteredRules.length} / ${library.items.length} 条，点击任意行展开依据与判定信号`"
              flush
            >
              <template #actions>
                <span v-if="!canMaintain" class="inline-flex items-center gap-1 text-xs text-muted-foreground">
                  <Lock class="size-3.5" :stroke-width="1.75" />
                  没有规则维护权限，这里只读
                </span>
                <span v-else-if="library.counts.disabled > 0" class="num text-xs text-muted-foreground">
                  已停用 {{ library.counts.disabled }} 条
                </span>
              </template>

              <!-- 筛选条 -->
              <div class="flex flex-wrap items-center justify-between gap-3 border-y border-border bg-muted/30 px-5 py-3">
                <div class="relative w-full sm:w-72">
                  <Search
                    class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
                    :stroke-width="1.75"
                  />
                  <Input
                    v-model="keyword"
                    type="search"
                    placeholder="按编号、名称或依据搜索"
                    class="h-8 pl-8 text-xs"
                  />
                </div>

                <div class="flex flex-wrap items-center gap-2">
                  <Segmented v-model="stageFilter" :options="stageOptions" />

                  <label
                    data-test="filter-disabled"
                    class="inline-flex cursor-pointer items-center gap-1.5 rounded-sm border px-2.5 py-1.5 text-xs transition-colors select-none"
                    :class="onlyDisabled ? 'border-primary bg-primary-soft font-medium text-primary' : 'border-border bg-card text-muted-foreground hover:text-foreground'"
                  >
                    <input v-model="onlyDisabled" type="checkbox" class="sr-only" />
                    已停用
                  </label>
                  <label
                    data-test="filter-statutory"
                    class="inline-flex cursor-pointer items-center gap-1.5 rounded-sm border px-2.5 py-1.5 text-xs transition-colors select-none"
                    :class="onlyStatutory ? 'border-primary bg-primary-soft font-medium text-primary' : 'border-border bg-card text-muted-foreground hover:text-foreground'"
                  >
                    <input v-model="onlyStatutory" type="checkbox" class="sr-only" />
                    <Gavel class="size-3.5" :stroke-width="1.75" />
                    法定情形
                  </label>

                  <Button
                    v-if="hasActiveFilters"
                    size="sm"
                    variant="outline"
                    class="h-8 text-xs"
                    @click="resetFilters"
                  >
                    <RotateCcw class="size-3.5" :stroke-width="1.75" />
                    重置筛选
                  </Button>
                </div>
              </div>

              <!-- 空态 -->
              <div v-if="filteredRules.length === 0" class="p-8">
                <EmptyState
                  :icon="SlidersHorizontal"
                  title="没有符合条件的规则"
                  description="当前筛选条件下未匹配到规则，可以清空筛选查看全部规则。"
                >
                  <template #action>
                    <Button size="sm" variant="outline" @click="resetFilters">清空筛选</Button>
                  </template>
                </EmptyState>
              </div>

              <!-- 规则表格 -->
              <div v-else class="overflow-x-auto">
                <table class="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr class="border-b border-border bg-muted/50 text-xs font-medium text-muted-foreground">
                      <th class="w-[104px] px-4 py-2.5">编号</th>
                      <th class="min-w-[260px] px-3 py-2.5">特征名称</th>
                      <th class="w-[122px] px-3 py-2.5">所属类别</th>
                      <th class="w-[132px] px-3 py-2.5">等级</th>
                      <th class="w-[92px] px-3 py-2.5">强度</th>
                      <th class="w-[88px] px-3 py-2.5 text-right">近期命中</th>
                      <th class="w-[64px] px-4 py-2.5 text-right">启用</th>
                    </tr>
                  </thead>
                  <tbody>
                    <template v-for="rule in pagedRules" :key="rule.code">
                      <tr
                        :data-rule-id="rule.code"
                        tabindex="0"
                        class="cursor-pointer border-b border-border transition-colors hover:bg-muted/50 focus-visible:bg-primary-soft/40 focus-visible:outline-none"
                        :class="expandedRuleCode === rule.code ? 'bg-primary-soft/40' : 'even:bg-muted/20'"
                        @click="toggleExpand(rule.code)"
                        @keydown="onRowKeydown($event, rule.code)"
                      >
                        <td class="px-4 py-2.5 align-middle whitespace-nowrap">
                          <div class="flex items-center gap-1.5">
                            <component
                              :is="expandedRuleCode === rule.code ? ChevronDown : ChevronRight"
                              class="size-3.5 shrink-0 text-muted-foreground"
                              :stroke-width="1.75"
                            />
                            <span class="num text-xs font-medium tracking-[0.06em] text-foreground">{{ rule.code }}</span>
                          </div>
                        </td>
                        <td class="px-3 py-2.5 align-middle text-[13px] leading-[1.55] font-medium text-foreground">
                          <div class="flex items-center gap-2">
                            <span class="min-w-0">{{ sanitizeRuleText(rule.name) }}</span>
                            <span
                              v-if="rule.statutory"
                              class="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-muted px-1.5 py-0.5 text-[12px] text-muted-foreground"
                            >
                              <Gavel class="size-3" :stroke-width="1.75" aria-hidden="true" />
                              法定
                            </span>
                          </div>
                        </td>
                        <td class="px-3 py-2.5 align-middle text-[13px] text-muted-foreground">
                          {{ rule.category_name }}
                        </td>
                        <td class="px-3 py-2.5 align-middle whitespace-nowrap">
                          <span class="inline-flex shrink-0 items-center gap-1.5 px-0.5 text-[13px] font-medium" :class="ruleGradeClasses(rule.grade)">
                            <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                            {{ rule.grade }}
                          </span>
                        </td>
                        <td class="px-3 py-2.5 align-middle" @click.stop>
                          <!-- 强度直接改：保存到后端，下一次分析起生效。单字标签避免列宽换行，全称在详情里 -->
                          <div class="inline-flex rounded-sm border border-border bg-card p-0.5">
                            <button
                              v-for="option in [
                                { value: 'strong' as const, label: '强', full: STRENGTH_LABEL.strong },
                                { value: 'weak' as const, label: '弱', full: STRENGTH_LABEL.weak },
                              ]"
                              :key="option.value"
                              type="button"
                              class="w-9 rounded-sm py-0.5 text-xs transition-colors"
                              :class="rule.strength === option.value
                                ? 'bg-primary-soft font-medium text-primary'
                                : 'text-muted-foreground hover:text-foreground'"
                              :disabled="!canMaintain || updateMutation.isPending.value"
                              :aria-label="`把规则 ${rule.code} 的强度调成${option.full}`"
                              :title="option.full"
                              @click="onSetStrength(rule, option.value)"
                            >
                              {{ option.label }}
                            </button>
                          </div>
                        </td>
                        <td class="num px-3 py-2.5 text-right align-middle text-[13px] font-medium" :class="rule.hits > 0 ? 'text-foreground' : 'text-foreground-3'">
                          {{ rule.hits }}
                        </td>
                        <td class="px-4 py-2.5 text-right align-middle" @click.stop>
                          <Switch
                            :model-value="rule.enabled"
                            :disabled="!canMaintain || updateMutation.isPending.value"
                            :aria-label="`启停规则 ${rule.code}`"
                            @update:model-value="(val: boolean) => onToggleEnabled(rule, val)"
                          />
                        </td>
                      </tr>

                      <RuleDetailRow v-if="expandedRuleCode === rule.code" :rule="rule" />
                    </template>
                  </tbody>
                </table>
                <div class="border-t border-border px-4 py-3">
                  <Pagination :page="page" :page-size="PAGE_SIZE" :total="filteredRules.length" class="text-xs" @change="(value) => (page = value)" />
                </div>
              </div>
            </Panel>
          </div>
        </div>

        <!-- 规则包导入：校验与入库在后端，导入成功的说明写在对话框里 -->
        <p class="px-1 text-xs leading-[1.65] text-muted-foreground">
          命中数是各项目最近一次分析里这条规则出的线索条数（人工排除的不算）；改动的启停与强度只影响下一次分析。
        </p>
      </template>
    </div>
    <RulePackImportDialog v-model:open="importOpen" />
  </AppShell>
</template>
