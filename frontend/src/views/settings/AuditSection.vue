<script setup lang="ts">
/**
 * 审计记录：时间、谁、做了什么、对象、结果。
 * 按人、按操作类型筛选，按关键词搜索，分页查看。
 * 操作名称用人话（“删除项目”“向助手提问”），不出现英文操作码。
 */
import { useQuery } from '@tanstack/vue-query'
import { Search, ScrollText, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import MiniBars from '@/components/common/MiniBars.vue'
import Panel from '@/components/common/Panel.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Pagination } from '@/components/ui/pagination'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { settingsSource } from '@/lib/data/settings'
import { formatTime } from '@/lib/format'
import { AUDIT_GROUPS, type AuditGroup, type AuditOutcome } from '@/lib/types/settings'

const PAGE_SIZE = 10
const ALL = '__all__'

const query = useQuery({
  queryKey: ['settings', 'audit'],
  queryFn: () => settingsSource.getAudit(),
})

const entries = computed(() => query.data.value ?? [])

const actorFilter = ref(ALL)
const groupFilter = ref<'all' | AuditGroup>('all')
const keyword = ref('')
const page = ref(1)

watch([actorFilter, groupFilter, keyword], () => {
  page.value = 1
})

const actors = computed(() => {
  const names = new Set<string>()
  for (const entry of entries.value) names.add(entry.actor)
  return [...names].sort((a, b) => a.localeCompare(b, 'zh-Hans-CN'))
})

const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  return entries.value.filter((entry) => {
    if (actorFilter.value !== ALL && entry.actor !== actorFilter.value) return false
    if (groupFilter.value !== 'all' && entry.group !== groupFilter.value) return false
    if (q && !`${entry.action}${entry.target}${entry.actor}`.toLowerCase().includes(q)) return false
    return true
  })
})

const paged = computed(() => filtered.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE))

const auditStats = computed<StatBandItem[]>(() => {
  const list = entries.value
  const by = (outcome: AuditOutcome) => list.filter((entry) => entry.outcome === outcome).length
  return [
    { label: '审计记录', value: list.length, unit: '条', tone: 'primary' },
    { label: '成功', value: by('成功'), unit: '条', tone: 'ok' },
    { label: '未成功', value: by('未成功'), unit: '条', tone: by('未成功') ? 'suspect' : 'muted' },
    { label: '已拒绝', value: by('已拒绝'), unit: '条', tone: by('已拒绝') ? 'high' : 'muted' },
    { label: '操作人', value: new Set(list.map((entry) => entry.actor)).size, unit: '人' },
  ]
})

const auditBars = computed(() =>
  AUDIT_GROUPS.map((group) => {
    const value = entries.value.filter((entry) => entry.group === group).length
    return {
      label: group,
      value,
      tone: 'brand' as const,
      active: groupFilter.value === group,
      hint: `${group}：${value} 条`,
    }
  }),
)

const filtersActive = computed(() => actorFilter.value !== ALL || groupFilter.value !== 'all' || keyword.value.trim().length > 0)

function resetFilters() {
  actorFilter.value = ALL
  groupFilter.value = 'all'
  keyword.value = ''
}

/** 结果三重编码：文字之外再加边框与底色；未成功与被拒绝都算没办成，用琥珀与红区分 */
const OUTCOME_CLASS: Record<AuditOutcome, string> = {
  成功: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok',
  未成功: 'border-grade-suspect-border bg-grade-suspect-bg text-grade-suspect',
  已拒绝: 'border-grade-high-border bg-grade-high-bg text-grade-high',
}
</script>

<template>
  <div class="space-y-5">
    <!-- 加载骨架 -->
    <div v-if="query.isPending.value" class="space-y-5">
      <div class="panel p-5"><Skeleton class="h-8 w-full" /></div>
      <div class="panel p-5 space-y-3">
        <Skeleton v-for="row in 8" :key="row" class="h-10 w-full" />
      </div>
    </div>

    <ErrorNotice v-else-if="query.error.value" :error="query.error.value" @retry="query.refetch()" />

    <template v-else>
      <StatBand :items="auditStats" />
      <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
        <div class="min-w-0 xl:col-span-3">
          <Panel title="按操作类型" description="点一下只看这一类">
            <MiniBars :rows="auditBars" clickable @select="(label) => { const found = AUDIT_GROUPS.find((group) => group === label); if (found) groupFilter = groupFilter === found ? 'all' : found }" />
          </Panel>
        </div>
        <div class="flex min-w-0 flex-col gap-4 xl:col-span-9">
      <!-- 筛选 -->
      <Panel flush>
        <div class="flex flex-wrap items-center gap-3 px-5 py-3.5">
          <Select v-model="actorFilter">
            <SelectTrigger class="h-8 w-44 text-[13px]" aria-label="按操作人筛选">
              <SelectValue placeholder="全部人员" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="ALL">全部人员</SelectItem>
              <SelectItem v-for="actor in actors" :key="actor" :value="actor">{{ actor }}</SelectItem>
            </SelectContent>
          </Select>

          <Select v-model="groupFilter">
            <SelectTrigger class="h-8 w-40 text-[13px]" aria-label="按操作类型筛选">
              <SelectValue placeholder="全部类型" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部类型</SelectItem>
              <SelectItem v-for="group in AUDIT_GROUPS" :key="group" :value="group">{{ group }}</SelectItem>
            </SelectContent>
          </Select>

          <div class="relative w-64 max-w-full">
            <Search
              :size="15"
              :stroke-width="1.75"
              class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input v-model="keyword" placeholder="搜索做了什么、对象或人" class="h-8 pr-8 pl-8 text-[13px]" aria-label="搜索审计记录" />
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

          <Button v-if="filtersActive" variant="ghost" size="sm" class="text-muted-foreground" @click="resetFilters">
            <X :size="14" :stroke-width="1.75" />
            清除筛选
          </Button>
        </div>
      </Panel>

      <Panel
        title="审计记录"
        :description="`共 ${filtered.length} 条，按时间从近到远排列；记录只追加、不修改，账号停用后照常保留。`"
        flush
      >
        <EmptyState
          v-if="!filtered.length"
          class="m-5 border-none"
          :icon="ScrollText"
          :title="filtersActive ? '当前筛选下没有审计记录' : '还没有审计记录'"
          :description="
            filtersActive
              ? '换一个操作人、操作类型或关键词试试。'
              : '登录、开始分析、复核线索、导出报告这些操作都会记到这里。'
          "
        >
          <Button v-if="filtersActive" variant="outline" @click="resetFilters">清除筛选</Button>
        </EmptyState>

        <template v-else>
          <Table>
            <TableHeader>
              <TableRow class="bg-muted/50 hover:bg-muted/50">
                <TableHead scope="col" class="w-40 pl-5">时间</TableHead>
                <TableHead scope="col" class="w-32">谁</TableHead>
                <TableHead scope="col" class="w-44">做了什么</TableHead>
                <TableHead scope="col" class="min-w-[240px]">对象</TableHead>
                <TableHead scope="col" class="w-28 pr-5">结果</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow v-for="entry in paged" :key="entry.id" class="h-12 transition-colors duration-150 hover:bg-muted/60">
                <TableCell class="pl-5 text-[13px] text-muted-foreground tabular-nums">{{ formatTime(entry.at) }}</TableCell>
                <TableCell class="text-[13px] text-foreground">{{ entry.actor }}</TableCell>
                <TableCell class="text-[13px] text-foreground">{{ entry.action }}</TableCell>
                <TableCell class="max-w-0 text-[13px] text-muted-foreground">
                  <span class="block truncate" :title="entry.target">{{ entry.target || '—' }}</span>
                </TableCell>
                <TableCell class="pr-5">
                  <span class="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium" :class="OUTCOME_CLASS[entry.outcome]">
                    <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                    {{ entry.outcome }}
                  </span>
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>

          <div v-if="filtered.length > PAGE_SIZE" class="border-t border-border px-5 py-3">
            <Pagination :page="page" :page-size="PAGE_SIZE" :total="filtered.length" @change="(value) => (page = value)" />
          </div>
        </template>
      </Panel>
        </div>
      </div>
    </template>
  </div>
</template>
