<script setup lang="ts">
/**
 * 规则库页：回答“系统按什么规则找线索，规则合不合我的实际”。
 * 结构：九类特征总览 + 招标文件体检七类情形（A1–A7） -> 规则包 -> 规则列表（行内展开明细与阈值调节）+ 改动记录。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { BookOpen, ChevronDown, ChevronRight, Lock, RotateCcw, Search, SlidersHorizontal, Upload } from '@lucide/vue'
import { computed, ref } from 'vue'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import RuleCategoryOverview from '@/components/rules/RuleCategoryOverview.vue'
import RuleChangeLog from '@/components/rules/RuleChangeLog.vue'
import RuleDetailRow from '@/components/rules/RuleDetailRow.vue'
import RulePackBar from '@/components/rules/RulePackBar.vue'
import RulePackImportDialog from '@/components/rules/RulePackImportDialog.vue'
import { categoryNameOf, ruleGradeClasses, sanitizeRuleText } from '@/components/rules/ruleLabels'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { useAuth } from '@/composables/useAuth'
import AppShell from '@/layouts/AppShell.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import { ruleLibrarySource } from '@/lib/data'
import type { RuleInput } from '@/lib/types/library'

const auth = useAuth()
const queryClient = useQueryClient()
const canMaintain = computed(() => auth.has('rule.maintain'))

const selectedCategory = ref('')
const selectedPack = ref('')
const statusFilter = ref<'all' | 'enabled' | 'disabled'>('all')
const keyword = ref('')
const expandedRuleId = ref<string | null>(null)
const feedbackText = ref('')

const libraryQuery = useQuery({
  queryKey: ['rules', 'library'],
  queryFn: () => ruleLibrarySource.getLibrary(),
  retry: false,
})

const library = computed(() => libraryQuery.data.value)
/** 导入规则包 */
const importOpen = ref(false)

const updateMutation = useMutation({
  mutationFn: ({ id, input }: { id: string; input: RuleInput }) => ruleLibrarySource.updateRule(id, input),
  onSuccess: async (updated) => {
    feedbackText.value = `已更新规则 ${updated.id}（${sanitizeRuleText(updated.name)}）`
    await queryClient.invalidateQueries({ queryKey: ['rules', 'library'] })
    await libraryQuery.refetch()
  },
})

const filteredRules = computed(() => {
  const list = library.value?.rules ?? []
  const q = keyword.value.trim().toLowerCase()
  return list.filter((rule) => {
    if (selectedCategory.value && rule.category !== selectedCategory.value) return false
    if (selectedPack.value && rule.pack !== selectedPack.value) return false
    if (statusFilter.value === 'enabled' && !rule.enabled) return false
    if (statusFilter.value === 'disabled' && rule.enabled) return false
    if (q) {
      const hitId = rule.id.toLowerCase().includes(q)
      const hitName = sanitizeRuleText(rule.name).toLowerCase().includes(q)
      const hitCat = categoryNameOf(rule.category).toLowerCase().includes(q)
      if (!hitId && !hitName && !hitCat) return false
    }
    return true
  })
})

const hasActiveFilters = computed(
  () => Boolean(selectedCategory.value || selectedPack.value || statusFilter.value !== 'all' || keyword.value.trim()),
)

function resetFilters() {
  selectedCategory.value = ''
  selectedPack.value = ''
  statusFilter.value = 'all'
  keyword.value = ''
}

function toggleExpand(ruleId: string) {
  expandedRuleId.value = expandedRuleId.value === ruleId ? null : ruleId
}

function onToggleEnabled(ruleId: string, enabled: boolean) {
  if (!canMaintain.value) return
  updateMutation.mutate({ id: ruleId, input: { enabled } })
}

function onSaveThresholds(ruleId: string, thresholds: Record<string, number>) {
  if (!canMaintain.value) return
  updateMutation.mutate({ id: ruleId, input: { thresholds } })
}
</script>

<template>
  <AppShell>
    <div class="space-y-5">
      <PageHeader title="规则库" description="系统按哪条规则去比对、这条规则有多硬；规则可查、可调阈值，改动留痕">
        <template #actions>
          <Button variant="outline" @click="importOpen = true">
            <Upload :size="15" :stroke-width="1.75" aria-hidden="true" />
            导入规则包
          </Button>
        </template>
      </PageHeader>
      <!-- 加载骨架 -->
      <template v-if="libraryQuery.isPending.value">
        <div class="panel p-5 space-y-3">
          <Skeleton class="h-5 w-40" />
          <div class="grid grid-cols-3 gap-3 xl:grid-cols-9">
            <Skeleton v-for="n in 9" :key="n" class="h-24 w-full" />
          </div>
        </div>
        <div class="panel p-5 space-y-3">
          <Skeleton class="h-5 w-32" />
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <Skeleton v-for="n in 5" :key="n" class="h-28 w-full" />
          </div>
        </div>
        <div class="panel p-5 space-y-3">
          <Skeleton class="h-8 w-72" />
          <Skeleton v-for="n in 6" :key="n" class="h-11 w-full" />
        </div>
      </template>

      <!-- 出错重试 -->
      <ErrorNotice
        v-else-if="libraryQuery.isError.value"
        :error="libraryQuery.error.value"
        @retry="libraryQuery.refetch()"
      />

      <!-- 正常内容 -->
      <template v-else-if="library">
        <!-- 与知识库的分工：一句话讲清两边各管什么，不让读者在两边之间来回猜 -->
        <section class="panel px-5 py-4">
          <div class="flex flex-wrap items-start gap-x-8 gap-y-3">
            <div class="flex min-w-0 flex-1 items-start gap-2.5">
              <SlidersHorizontal :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
              <div class="min-w-0">
                <p class="text-[13px] font-semibold text-foreground">规则库：机器怎么判</p>
                <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">
                  一条条可执行的比对规则：编号、所属特征、规则等级、判定信号与阈值。分析时由规则引擎逐条执行，
                  命中就产出一条线索。这里改的是“判不判、判多重”。
                </p>
              </div>
            </div>
            <div class="flex min-w-0 flex-1 items-start gap-2.5">
              <BookOpen :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
              <div class="min-w-0">
                <p class="text-[13px] font-semibold text-foreground">知识库：依据是什么</p>
                <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">
                  法规、案例、手法、术语这类给人读的材料：这条规则为什么这么定、依据哪一条法、别人是怎么发现的。
                  规则引用它，但规则本身不写在这里。
                </p>
              </div>
            </div>
            <RouterLink
              to="/knowledge"
              class="inline-flex shrink-0 items-center gap-1 self-center text-[13px] text-primary hover:underline"
            >
              去知识库
              <ChevronRight :size="13" :stroke-width="1.75" aria-hidden="true" />
            </RouterLink>
          </div>
        </section>

        <!-- 规则包 -->
        <RulePackBar
          :packs="library.packs"
          :selected-pack="selectedPack"
          @select="(key) => (selectedPack = key)"
        />

        <!-- 左分类 + 右规则表 + 改动记录 -->
        <div class="grid grid-cols-1 gap-5 xl:grid-cols-12">
          <div class="min-w-0 xl:col-span-3">
            <RuleCategoryOverview
              :stats="library.categories"
              :selected-category="selectedCategory"
              @select="(key) => (selectedCategory = key)"
            />
          </div>

          <div class="min-w-0 xl:col-span-9">
            <Panel
              :title="selectedCategory ? `规则列表 · ${categoryNameOf(selectedCategory)}` : '规则列表'"
              :description="`当前显示 ${filteredRules.length} / ${library.rules.length} 条，点击任意行展开判断逻辑与阈值`"
              flush
            >
              <template #actions>
                <span v-if="!canMaintain" class="inline-flex items-center gap-1 text-xs text-muted-foreground">
                  <Lock class="size-3.5" :stroke-width="1.75" />
                  只有规则维护人员可以修改
                </span>
                <span v-else-if="feedbackText" class="text-xs font-medium text-primary">
                  {{ feedbackText }}
                </span>
              </template>

              <!-- 筛选条 -->
              <div class="flex flex-wrap items-center justify-between gap-3 border-t border-b border-border bg-muted/30 px-5 py-3">
                <div class="relative w-full sm:w-72">
                  <Search
                    class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
                    :stroke-width="1.75"
                  />
                  <Input
                    v-model="keyword"
                    type="search"
                    placeholder="按规则编号、名称或特征搜索"
                    class="h-8 pl-8 text-xs"
                  />
                </div>

                <div class="flex flex-wrap items-center gap-2">
                  <div class="inline-flex rounded-sm border border-border bg-card p-0.5 text-xs">
                    <button
                      v-for="opt in [
                        { key: 'all', label: '全部' },
                        { key: 'enabled', label: '已启用' },
                        { key: 'disabled', label: '已停用' },
                      ] as const"
                      :key="opt.key"
                      type="button"
                      class="rounded-sm px-2.5 py-1 font-medium transition-colors"
                      :class="statusFilter === opt.key ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'"
                      @click="statusFilter = opt.key"
                    >
                      {{ opt.label }}
                    </button>
                  </div>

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
                      <th class="w-[108px] px-4 py-2.5">编号</th>
                      <th class="min-w-[280px] px-3 py-2.5">规则名称</th>
                      <th class="w-[130px] px-3 py-2.5">所属特征</th>
                      <th class="w-[150px] px-3 py-2.5">规则等级</th>
                      <th class="w-[96px] px-3 py-2.5 text-right">近期命中</th>
                      <th class="w-[68px] px-4 py-2.5 text-right">启用</th>
                    </tr>
                  </thead>
                  <tbody>
                    <template v-for="rule in filteredRules" :key="rule.id">
                      <tr
                        :data-rule-id="rule.id"
                        tabindex="0"
                        class="cursor-pointer border-b border-border transition-colors hover:bg-muted/50 focus-visible:bg-primary-soft/40 focus-visible:outline-none"
                        :class="expandedRuleId === rule.id ? 'bg-primary-soft/40' : 'even:bg-muted/20'"
                        @click="toggleExpand(rule.id)"
                        @keydown.enter.prevent="toggleExpand(rule.id)"
                        @keydown.space.prevent="toggleExpand(rule.id)"
                      >
                        <td class="px-4 py-2.5 align-middle whitespace-nowrap">
                          <div class="flex items-center gap-1.5">
                            <component
                              :is="expandedRuleId === rule.id ? ChevronDown : ChevronRight"
                              class="size-3.5 shrink-0 text-muted-foreground"
                              :stroke-width="1.75"
                            />
                            <span class="num text-xs font-medium tracking-[0.06em] text-foreground">
                              {{ rule.id }}
                            </span>
                          </div>
                        </td>
                        <td class="px-3 py-2.5 align-middle text-[13px] leading-[1.55] font-medium text-foreground">
                          {{ sanitizeRuleText(rule.name) }}
                        </td>
                        <td class="px-3 py-2.5 align-middle text-[13px] text-muted-foreground">
                          {{ categoryNameOf(rule.category) }}
                        </td>
                        <td class="px-3 py-2.5 align-middle whitespace-nowrap">
                          <span class="inline-flex shrink-0 items-center gap-1.5 px-0.5 text-[13px] font-medium" :class="ruleGradeClasses(rule.grade)">
                            <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                            {{ rule.grade }}
                          </span>
                          <span v-if="rule.statutory" class="ml-2 rounded-full bg-muted px-1.5 py-0.5 text-[12px] text-muted-foreground">法定</span>
                        </td>
                        <td class="num px-3 py-2.5 text-right align-middle text-[13px] font-medium text-foreground">
                          {{ rule.hits_recent }}
                        </td>
                        <td class="num px-3 py-2.5 text-right align-middle text-[12px] text-muted-foreground">
                          {{ rule.false_reports }}
                        </td>
                        <td class="px-4 py-2.5 text-right align-middle" @click.stop>
                          <Switch
                            :model-value="rule.enabled"
                            :disabled="!canMaintain || updateMutation.isPending.value"
                            :aria-label="`启停规则 ${rule.id}`"
                            @update:model-value="(val: boolean) => onToggleEnabled(rule.id, val)"
                          />
                        </td>
                      </tr>

                      <RuleDetailRow
                        v-if="expandedRuleId === rule.id"
                        :rule="rule"
                        :can-maintain="canMaintain"
                        :saving="updateMutation.isPending.value"
                        @save-thresholds="onSaveThresholds"
                      />
                    </template>
                  </tbody>
                </table>
              </div>
            </Panel>
          </div>

        </div>

        <!-- 改动记录：单独一行，读起来才不挤 -->
        <RuleChangeLog :changes="library.changes" />
      </template>
    </div>
    <RulePackImportDialog v-model:open="importOpen" />
  </AppShell>
</template>
