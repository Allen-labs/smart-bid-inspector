<script setup lang="ts">
/**
 * 检索平台：能接哪些数据，接上了没有，查到了什么。
 * 顶部联网开关加三个状态数；检索源按分组排列，支持按状态筛选与按名称搜索；
 * 检索结果一张表，可按项目、按企业筛选；右上角登记人工查询。
 * 项目分析页的“待补数据”会链到这里。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Database, FileText, Lock, Plus, Search, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import ManualQueryDialog from '@/components/retrieval/ManualQueryDialog.vue'
import SourceCard from '@/components/retrieval/SourceCard.vue'
import SourceEditDialog from '@/components/retrieval/SourceEditDialog.vue'
import CredentialDialog from '@/components/retrieval/CredentialDialog.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Segmented, type SegmentOption } from '@/components/ui/segmented'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAuth } from '@/composables/useAuth'
import { useProjects } from '@/composables/useData'
import AppShell from '@/layouts/AppShell.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import { retrievalSourceApi } from '@/lib/data'
import { errorText } from '@/lib/api'
import { formatTime } from '@/lib/format'
import type { ManualQueryInput, RetrievalSourceInput, SourceStatus } from '@/lib/types/agent'
import CountUp from '@/components/viz/CountUp.vue'

const auth = useAuth()
const canConfigure = computed(() => auth.has('external.configure'))
const queryClient = useQueryClient()

/* ---------------------------------- 取数 ---------------------------------- */

const platformQuery = useQuery({
  queryKey: ['retrieval', 'platform'],
  queryFn: () => retrievalSourceApi.getPlatform(),
})
const platform = computed(() => platformQuery.data.value ?? null)
const sources = computed(() => platform.value?.sources ?? [])
const records = computed(() => platform.value?.records ?? [])

const projectsQuery = useProjects()
const projects = computed(() => (projectsQuery.data.value ?? []).map((item) => ({ id: item.id, name: item.name })))

function invalidate() {
  void queryClient.invalidateQueries({ queryKey: ['retrieval', 'platform'] })
}

/* ---------------------------------- 联网开关 ---------------------------------- */

const networkMutation = useMutation({
  mutationFn: (enabled: boolean) => retrievalSourceApi.setNetworkEnabled(enabled),
  onSuccess: (_result, enabled) => {
    invalidate()
    toast.success(enabled ? '已打开联网开关，自动检索随分析运行' : '已关闭联网开关，自动检索暂停')
  },
  onError: () => toast.error('开关没有保存成功，请重试'),
})

/* ---------------------------------- 检索源：状态筛选与搜索 ---------------------------------- */

type StatusFilter = 'all' | SourceStatus
const statusFilter = ref<StatusFilter>('all')
const sourceKeyword = ref('')

const STATUS_LABEL: Record<SourceStatus, string> = {
  available: '可用',
  needs_credentials: '需要凭据',
  manual: '只能人工查询',
  disabled: '已停用',
}

const statusCounts = computed<Record<StatusFilter, number>>(() => {
  const counts: Record<StatusFilter, number> = { all: sources.value.length, available: 0, needs_credentials: 0, manual: 0, disabled: 0 }
  for (const source of sources.value) counts[source.status] += 1
  return counts
})

const statusOptions = computed<SegmentOption[]>(() => [
  { value: 'all', label: '全部', count: statusCounts.value.all },
  { value: 'available', label: STATUS_LABEL.available, count: statusCounts.value.available },
  { value: 'needs_credentials', label: STATUS_LABEL.needs_credentials, count: statusCounts.value.needs_credentials },
  { value: 'manual', label: STATUS_LABEL.manual, count: statusCounts.value.manual },
  { value: 'disabled', label: STATUS_LABEL.disabled, count: statusCounts.value.disabled },
])

/** 顶部三个状态数：点了下面的列表只看这一类，再点一次回到全部 */
function toggleStatus(value: Exclude<StatusFilter, 'all'>) {
  statusFilter.value = statusFilter.value === value ? 'all' : value
}

const GROUP_ORDER = ['企业工商', '股东高管', '信用', '资质', '法规标准', '招采公告', '司法', '历史中标', '其他']

const filteredSources = computed(() => {
  const keyword = sourceKeyword.value.trim().toLowerCase()
  return sources.value.filter((source) => {
    if (statusFilter.value !== 'all' && source.status !== statusFilter.value) return false
    if (keyword && !source.name.toLowerCase().includes(keyword)) return false
    return true
  })
})

const groupedSources = computed(() => {
  const groups = new Map<string, typeof sources.value>()
  for (const source of filteredSources.value) {
    const list = groups.get(source.group) ?? []
    list.push(source)
    groups.set(source.group, list)
  }
  return [...GROUP_ORDER]
    .filter((group) => groups.has(group))
    .map((group) => ({ group, items: groups.get(group) ?? [] }))
})

/* ---------------------------------- 检索结果 ---------------------------------- */

const recordProject = ref('all')
const recordCompany = ref('')

const filteredRecords = computed(() => {
  const keyword = recordCompany.value.trim().toLowerCase()
  return [...records.value]
    .filter((record) => {
      if (recordProject.value !== 'all' && record.project_id !== recordProject.value) return false
      if (keyword && !record.company.toLowerCase().includes(keyword)) return false
      return true
    })
    .sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime())
})

const recordFiltersActive = computed(() => recordProject.value !== 'all' || recordCompany.value.trim().length > 0)

function resetRecordFilters() {
  recordProject.value = 'all'
  recordCompany.value = ''
}

/* ---------------------------------- 凭据 ---------------------------------- */

const credentialSourceId = ref<string | null>(null)
const credentialOpen = computed({
  get: () => credentialSourceId.value !== null,
  set: (value: boolean) => {
    if (!value) credentialSourceId.value = null
  },
})
const credentialSource = computed(() => sources.value.find((item) => item.id === credentialSourceId.value) ?? null)

/* ---------------------------------- 人工查询登记 ---------------------------------- */

const registerOpen = ref(false)
/** 从某个检索源的“登记结果”进来时，表单预选这个源 */
const registerSourceId = ref<string | null>(null)

const registerMutation = useMutation({
  mutationFn: (input: ManualQueryInput) => retrievalSourceApi.registerManualQuery(input),
  onSuccess: (record) => {
    invalidate()
    registerOpen.value = false
    recordProject.value = 'all'
    recordCompany.value = ''
    toast.success(`已登记「${record.company}」的人工查询`)
  },
  onError: () => toast.error('没有登记成功，请重试'),
})

/* ---------------------------------- 编辑检索源 ---------------------------------- */

const editingSourceId = ref<string | null>(null)
const editOpen = computed({
  get: () => editingSourceId.value !== null,
  set: (value: boolean) => {
    if (!value) editingSourceId.value = null
  },
})
const editingSource = computed(() => sources.value.find((item) => item.id === editingSourceId.value) ?? null)

const updateMutation = useMutation({
  mutationFn: (input: RetrievalSourceInput) => retrievalSourceApi.updateSource(input),
  onSuccess: (source) => {
    invalidate()
    editOpen.value = false
    toast.success(`已更新检索源「${source.name}」`)
  },
  onError: (error) => toast.error('没有保存成功', { description: errorText(error) }),
})
</script>

<template>
  <AppShell>
    <div class="space-y-5">
      <PageHeader title="检索平台" description="能接哪些检索源、接上了没有；人工查询登记留证，供复核引用" />
      <!-- 加载骨架 -->
      <template v-if="platformQuery.isPending.value">
        <div class="panel px-5 py-4">
          <Skeleton class="h-14 w-full" />
        </div>
        <div class="panel p-5 space-y-4">
          <Skeleton class="h-6 w-48" />
          <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            <Skeleton v-for="row in 8" :key="row" class="h-40 w-full" />
          </div>
        </div>
        <div class="panel p-5 space-y-3">
          <Skeleton class="h-6 w-40" />
          <Skeleton v-for="row in 5" :key="row" class="h-12 w-full" />
        </div>
      </template>

      <!-- 出错重试 -->
      <ErrorNotice v-else-if="platformQuery.error.value" :error="platformQuery.error.value" @retry="platformQuery.refetch()" />

      <template v-else-if="platform">
        <!-- 顶部：联网开关 + 一句说明 + 三个状态数 -->
        <section class="panel flex flex-col gap-5 px-5 py-4 xl:flex-row xl:items-center xl:justify-between" aria-label="联网开关与检索源状态">
          <div class="flex items-start gap-3">
            <Switch
              class="mt-1"
              :model-value="platform.network_enabled"
              :disabled="!canConfigure || networkMutation.isPending.value"
              aria-label="联网开关"
              @update:model-value="(value: boolean) => networkMutation.mutate(value)"
            />
            <div class="min-w-0">
              <p class="text-sm leading-[1.4] font-medium text-foreground">联网开关</p>
              <p class="mt-0.5 max-w-[34rem] text-[12.5px] leading-[1.65] text-muted-foreground">
                关掉后，所有自动检索停止，分析只用本地材料，缺的数据在结果里标成未分析；打开后，配好凭据的检索源随分析自动取数；只能人工查询的检索源始终靠人工登记。
              </p>
              <p v-if="!canConfigure" class="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                <Lock :size="12" :stroke-width="1.75" aria-hidden="true" />
                只有能配置检索源的人可以改
              </p>
            </div>
          </div>

          <div class="grid grid-cols-3 gap-1 xl:divide-x xl:divide-border">
            <button
              v-for="value in ['available', 'needs_credentials', 'manual'] as const"
              :key="value"
              type="button"
              class="rounded-md px-4 py-1.5 text-left transition-colors duration-150 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-primary"
              :class="statusFilter === value ? 'bg-primary-soft' : ''"
              :aria-pressed="statusFilter === value"
              :aria-label="`只看${STATUS_LABEL[value]}的检索源，共 ${statusCounts[value]} 个`"
              @click="toggleStatus(value)"
            >
              <p class="text-[28px] leading-none font-semibold tracking-tight text-foreground tabular-nums">
                <CountUp :value="statusCounts[value]" />
              </p>
              <p class="mt-1.5 text-xs" :class="statusFilter === value ? 'font-medium text-primary' : 'text-muted-foreground'">
                {{ STATUS_LABEL[value] }}
              </p>
            </button>
          </div>
        </section>

        <!-- 检索源列表 -->
        <Panel
          title="检索源"
          :description="`当前显示 ${filteredSources.length} / ${sources.length} 个，按能查到什么分组`"
          flush
        >
          <template #actions>
            <div class="relative w-64 max-w-full">
              <Search
                :size="15"
                :stroke-width="1.75"
                class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input v-model="sourceKeyword" placeholder="按检索源名称搜索" class="h-8 pr-8 pl-8 text-[13px]" aria-label="按检索源名称搜索" />
              <button
                v-if="sourceKeyword"
                type="button"
                class="absolute top-1/2 right-2 -translate-y-1/2 rounded-sm p-0.5 text-muted-foreground hover:text-foreground"
                aria-label="清空搜索"
                @click="sourceKeyword = ''"
              >
                <X :size="14" :stroke-width="1.75" />
              </button>
            </div>
          </template>

          <div class="flex flex-wrap items-center justify-between gap-3 border-y border-border bg-muted/30 px-5 py-2.5">
            <Segmented v-model="statusFilter" :options="statusOptions" class="max-w-full overflow-x-auto" />
            <span v-if="!canConfigure" class="flex items-center gap-1 text-xs text-muted-foreground">
              <Lock :size="12" :stroke-width="1.75" aria-hidden="true" />
              检索源由能配置检索源的人维护，这里只读
            </span>
          </div>

          <EmptyState
            v-if="!filteredSources.length"
            class="m-5 border-none"
            :icon="Database"
            :title="sourceKeyword.trim() ? `没有名称包含「${sourceKeyword.trim()}」的检索源` : '当前状态下没有检索源'"
            :description="sourceKeyword.trim() ? '换一个关键词，或清空搜索查看全部检索源。' : '换一个状态筛选，或查看全部检索源。'"
          >
            <Button variant="outline" @click="sourceKeyword = ''; statusFilter = 'all'">查看全部检索源</Button>
          </EmptyState>

          <div v-else class="pb-4">
            <div v-for="group in groupedSources" :key="group.group" class="mt-1">
              <div class="flex items-baseline gap-2 px-5 pt-4 pb-2">
                <h3 class="text-[13px] leading-[1.4] font-semibold text-foreground">{{ group.group }}</h3>
                <span class="text-xs text-muted-foreground tabular-nums">{{ group.items.length }}</span>
              </div>
              <div class="grid gap-3 px-5 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
                <SourceCard
                  v-for="source in group.items"
                  :key="source.id"
                  :source="source"
                  :can-configure="canConfigure"
                  @edit="(item) => (editingSourceId = item.id)"
                  @credential="(item) => (credentialSourceId = item.id)"
                  @manual="(item) => { registerSourceId = item.id; registerOpen = true }"
                />
              </div>
            </div>
          </div>
        </Panel>

        <!-- 检索结果 -->
        <Panel title="检索结果" :description="`共 ${filteredRecords.length} 条，自动检索与人工登记都在这里`" flush>
          <template #actions>
            <div class="flex flex-wrap items-center gap-2">
              <Select v-model="recordProject">
                <SelectTrigger class="h-8 w-56 max-w-full text-[13px]" aria-label="按项目筛选检索结果">
                  <SelectValue placeholder="全部项目" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">全部项目</SelectItem>
                  <SelectItem v-for="project in projects" :key="project.id" :value="project.id">
                    {{ project.name }}
                  </SelectItem>
                </SelectContent>
              </Select>
              <Input
                v-model="recordCompany"
                placeholder="按企业名搜索"
                class="h-8 w-56 max-w-full text-[13px]"
                aria-label="按企业名搜索检索结果"
              />
              <Button size="sm" @click="registerOpen = true">
                <Plus :size="15" :stroke-width="1.75" aria-hidden="true" />
                人工查询登记
              </Button>
            </div>
          </template>

          <EmptyState
            v-if="!filteredRecords.length"
            class="m-5 border-none"
            :icon="Database"
            :title="recordFiltersActive ? '当前筛选下没有检索结果' : '还没有检索结果'"
            :description="
              recordFiltersActive
                ? '换一个项目，或清空企业名搜索。'
                : '自动检索随分析运行；人工查到的结果用「人工查询登记」补进来。'
            "
          >
            <Button v-if="recordFiltersActive" variant="outline" @click="resetRecordFilters">清除筛选</Button>
            <Button v-else @click="registerOpen = true">人工查询登记</Button>
          </EmptyState>

          <Table v-else class="table-fixed">
            <TableHeader>
              <TableRow class="bg-muted/50 hover:bg-muted/50">
                <TableHead scope="col" class="w-[128px] pl-5">查询时间</TableHead>
                <TableHead scope="col" class="w-[19%]">项目</TableHead>
                <TableHead scope="col" class="w-[16%]">企业</TableHead>
                <TableHead scope="col" class="w-[16%]">检索源</TableHead>
                <TableHead scope="col" class="w-[84px]">方式</TableHead>
                <TableHead scope="col" class="w-[92px]">数据截至</TableHead>
                <TableHead scope="col" class="pr-5">查到了什么</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow v-for="record in filteredRecords" :key="record.id" class="h-14 align-top transition-colors duration-150 hover:bg-muted/60">
                <TableCell class="pl-5 text-[13px] whitespace-nowrap text-muted-foreground tabular-nums">
                  {{ formatTime(record.at) }}
                </TableCell>
                <TableCell>
                  <RouterLink
                    v-if="record.project_id"
                    :to="`/projects/${record.project_id}/analysis`"
                    class="block truncate text-[13px] text-primary hover:underline"
                    :title="record.project_name ?? undefined"
                  >
                    {{ record.project_name }}
                  </RouterLink>
                  <span v-else class="text-[13px] text-muted-foreground">—</span>
                </TableCell>
                <TableCell class="text-[13px] font-medium text-foreground">
                  <span class="block truncate" :title="record.company">{{ record.company }}</span>
                </TableCell>
                <TableCell class="text-[13px] text-muted-foreground">
                  <span class="block truncate" :title="record.source_name">{{ record.source_name }}</span>
                </TableCell>
                <TableCell>
                  <span
                    class="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap"
                    :class="record.kind === 'auto' ? 'border-border bg-secondary text-foreground' : 'border-primary/30 bg-primary-soft text-primary'"
                  >
                    <span class="size-1.5 rounded-full" :class="record.kind === 'auto' ? 'bg-muted-foreground' : 'bg-primary'" aria-hidden="true" />
                    {{ record.kind === 'auto' ? '自动' : '人工登记' }}
                  </span>
                </TableCell>
                <TableCell class="text-[13px] text-muted-foreground tabular-nums">
                  {{ record.data_as_of ?? '—' }}
                </TableCell>
                <TableCell class="pr-5">
                  <p class="line-clamp-2 text-[13px] leading-[1.6] text-foreground" :title="record.summary">{{ record.summary }}</p>
                  <p v-if="record.attachment" class="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                    <FileText :size="12" :stroke-width="1.75" aria-hidden="true" />
                    <span class="truncate" :title="record.attachment">存证：{{ record.attachment }}</span>
                  </p>
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </Panel>
      </template>
    </div>

    <CredentialDialog v-model:open="credentialOpen" :source="credentialSource" :can-configure="canConfigure" />

    <ManualQueryDialog
      v-model:open="registerOpen"
      :sources="sources"
      :projects="projects"
      :preselect="registerSourceId"
      :saving="registerMutation.isPending.value"
      @submit="(input) => registerMutation.mutate(input)"
    />

    <SourceEditDialog
      v-model:open="editOpen"
      :source="editingSource"
      :saving="updateMutation.isPending.value"
      :can-configure="canConfigure"
      @submit="(input) => updateMutation.mutate(input)"
    />
  </AppShell>
</template>
