<script setup lang="ts">
/**
 * 检索平台：能接哪些数据，接上了没有，查到了什么。
 * 数据全部来自后端（/api/verifiers、/api/network/policy、/api/credentials、/api/projects/{id}/verifications、
 * /api/refresh-plans），没有夹具回退：后端不可达时显示出错与重试，不展示任何假数据。
 * 结构：页头 → 全网检索 → 联网开关与状态数 → 检索源 → 刷新计划（有配置权限才显示）→ 检索结果。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Database, FileText, Lock, Plus, Search, TriangleAlert, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { ApiError } from '@/lib/api'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import MiniBars from '@/components/common/MiniBars.vue'
import Panel from '@/components/common/Panel.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import CredentialDialog from '@/components/retrieval/CredentialDialog.vue'
import ManualQueryDialog from '@/components/retrieval/ManualQueryDialog.vue'
import RefreshPlansPanel from '@/components/retrieval/RefreshPlansPanel.vue'
import SourceCard from '@/components/retrieval/SourceCard.vue'
import SourceEditDialog from '@/components/retrieval/SourceEditDialog.vue'
import WebSearchPanel from '@/components/retrieval/WebSearchPanel.vue'
import { Button } from '@/components/ui/button'
import { Pagination } from '@/components/ui/pagination'
import { Input } from '@/components/ui/input'
import { Segmented, type SegmentOption } from '@/components/ui/segmented'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAuth } from '@/composables/useAuth'
import { useProjects } from '@/composables/useData'
import AppShell from '@/layouts/AppShell.vue'
import { retrievalSourceApi } from '@/lib/data'
import { errorText } from '@/lib/api'
import { networkApi } from '@/lib/api/external'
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

/** 403 是「这个角色看不到检索源的配置」，不是故障：单独给说明，不给永远失败的重试按钮 */
const platformForbidden = computed(() => platformQuery.error.value instanceof ApiError && platformQuery.error.value.status === 403)

const projectsQuery = useProjects()
const projects = computed(() => (projectsQuery.data.value ?? []).map((item) => ({ id: item.id, name: item.name })))

function invalidate() {
  void queryClient.invalidateQueries({ queryKey: ['retrieval'] })
}

/* ---------------------------------- 联网开关与联网策略 ---------------------------------- */

/** 联网策略单独拉一次：开关要显示当前模式与「放宽待确认」的申请状态 */
const policyQuery = useQuery({
  queryKey: ['retrieval', 'policy'],
  queryFn: () => networkApi.get(),
})
const policy = computed(() => policyQuery.data.value ?? null)

const networkMutation = useMutation({
  mutationFn: async (enabled: boolean) => {
    await retrievalSourceApi.setNetworkEnabled(enabled)
    // 放宽要第二人确认：后端可能记了申请但模式没变，拉一次最新策略如实反馈
    return networkApi.get()
  },
  onSuccess: (fresh, enabled) => {
    invalidate()
    void queryClient.invalidateQueries({ queryKey: ['web-search', 'status'] })
    if (enabled && fresh.mode === 'offline' && fresh.pending_approval) {
      toast.warning('放宽申请已提交，等第二人确认后联网才会生效', {
        description: '确认之前所有检索源均不出网，分析仅使用本地材料。',
      })
    } else {
      toast.success(enabled ? '联网开关已开启，已配置凭据的检索源将随分析自动取数' : '联网开关已关闭，自动检索暂停')
    }
  },
  onError: (error) => toast.error('开关保存失败，请重试', { description: errorText(error) }),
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

const retrievalStats = computed<StatBandItem[]>(() => {
  if (!platform.value) return []
  return [
    { label: '检索源', value: sources.value.length, unit: '个', tone: 'primary' },
    { label: '可用', value: statusCounts.value.available, unit: '个', tone: statusCounts.value.available ? 'ok' : 'muted' },
    { label: '需要凭据', value: statusCounts.value.needs_credentials, unit: '个', tone: statusCounts.value.needs_credentials ? 'suspect' : 'muted' },
    { label: '只能人工查询', value: statusCounts.value.manual, unit: '个' },
    { label: '已停用', value: statusCounts.value.disabled, unit: '个', tone: 'muted' },
    { label: '检索记录', value: records.value.length, unit: '条' },
  ]
})

const sourceBars = computed(() =>
  (['available', 'needs_credentials', 'manual', 'disabled'] as const).map((key) => ({
    label: STATUS_LABEL[key],
    value: statusCounts.value[key],
    tone: (key === 'available' ? 'ok' : key === 'needs_credentials' ? 'suspect' : key === 'disabled' ? 'muted' : 'brand') as 'ok' | 'suspect' | 'muted' | 'brand',
    active: statusFilter.value === key,
    hint: `${STATUS_LABEL[key]}：${statusCounts.value[key]} 个`,
  })),
)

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

const RECORD_PAGE_SIZE = 15
const recordPage = ref(1)
const pagedRecords = computed(() =>
  filteredRecords.value.slice((recordPage.value - 1) * RECORD_PAGE_SIZE, recordPage.value * RECORD_PAGE_SIZE),
)
watch([recordProject, recordCompany], () => {
  recordPage.value = 1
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
/** 从某个检索源的「登记结果」进来时，表单预选这个源 */
const registerSourceId = ref<string | null>(null)

const registerMutation = useMutation({
  mutationFn: (input: ManualQueryInput) => retrievalSourceApi.registerManualQuery(input),
  onSuccess: (record) => {
    invalidate()
    registerOpen.value = false
    recordProject.value = 'all'
    recordCompany.value = ''
    toast.success(`已登记「${record.company}」的人工查询结果`)
  },
  onError: (error) => toast.error('登记失败，请重试', { description: errorText(error) }),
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
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})
</script>

<template>
  <AppShell>
    <div class="space-y-5">
      <PageHeader title="检索平台" description="检索源的接入状态与凭据配置；人工查询结果登记留证，供复核引用" />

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

      <!-- 没有配置权限：检索源与联网策略整块不显示，全网检索的状态仍然公开 -->
      <template v-else-if="platformForbidden">
        <WebSearchPanel />
        <section class="panel flex items-start gap-3 px-5 py-4">
          <Lock class="mt-0.5 size-4 shrink-0 text-muted-foreground" :stroke-width="1.75" aria-hidden="true" />
          <div class="min-w-0">
            <p class="text-[13px] font-medium text-foreground">检索源与联网策略需要配置权限</p>
            <p class="mt-1 text-xs leading-[1.7] text-muted-foreground">
              {{ errorText(platformQuery.error.value) }}。全网检索的状态与检索记录对所有账号可见；如需修改检索源、凭据或联网开关，请联系系统管理员开通「配置检索源」权限。
            </p>
          </div>
        </section>
      </template>

      <!-- 出错重试：没有夹具替身，后端不可达就直说 -->
      <ErrorNotice v-else-if="platformQuery.error.value" :error="platformQuery.error.value" @retry="platformQuery.refetch()" />

      <template v-else-if="platform">
        <StatBand :items="retrievalStats" />

        <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
          <div class="min-w-0 xl:col-span-3">
            <Panel title="检索源构成" description="点一下只看这一类">
              <MiniBars :rows="sourceBars" clickable @select="(label) => { const found = (['available','needs_credentials','manual','disabled'] as const).find((k) => STATUS_LABEL[k] === label); if (found) statusFilter = statusFilter === found ? 'all' : found }" />
            </Panel>
          </div>
          <div class="min-w-0 xl:col-span-9">
            <!-- 全网检索：检索能力状态 + 按投标人检索 -->
            <WebSearchPanel />
          </div>
        </div>

        <!-- 联网开关 + 当前模式 + 三个状态数 -->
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
              <p class="text-sm leading-[1.4] font-medium text-foreground">
                联网开关
                <span v-if="policy" class="ml-2 text-xs font-normal text-muted-foreground">
                  当前{{ policy.mode_name || '策略' }}<template v-if="policy.updated_by"> · 由 {{ policy.updated_by }} 设置</template>
                </span>
              </p>
              <p class="mt-0.5 max-w-[34rem] text-[13px] leading-[1.65] text-muted-foreground">
                关掉后，所有自动检索停止，分析只用本地材料，缺的数据在结果里标成未分析；打开后，配好凭据的检索源随分析自动取数；只能人工查询的检索源始终靠人工登记。放宽联网要第二人确认。
              </p>
              <!-- 放宽待确认：如实显示，不把「申请了」说成「已生效」 -->
              <p
                v-if="policy?.pending_approval"
                class="mt-1.5 flex items-center gap-1.5 rounded-sm border border-grade-suspect-border bg-grade-suspect-bg px-2 py-1 text-xs text-grade-suspect"
              >
                <TriangleAlert class="size-3.5 shrink-0" :stroke-width="1.75" aria-hidden="true" />
                有一笔放宽申请待确认：调成「{{ policy.pending_approval.mode === 'online' ? '在线' : '受限（白名单）' }}」{{ policy.pending_approval.requested_at ? `（${formatTime(policy.pending_approval.requested_at)} 提交）` : '' }}，确认前联网策略不变。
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

        <!-- 刷新计划：接口要求配置权限，没有权限的人整块不显示 -->
        <RefreshPlansPanel v-if="canConfigure" :sources="sources" />

        <!-- 检索结果 -->
        <Panel title="检索记录" :description="`共 ${filteredRecords.length} 条，人工查询登记的结果都在这里`" flush>
          <template #actions>
            <div class="flex flex-wrap items-center gap-2">
              <Select v-model="recordProject">
                <SelectTrigger class="h-8 w-56 max-w-full text-[13px]" aria-label="按项目筛选检索记录">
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
                aria-label="按企业名搜索检索记录"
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
            :title="recordFiltersActive ? '当前筛选下没有检索记录' : '还没有人工查询登记'"
            :description="
              recordFiltersActive
                ? '换一个项目，或清空企业名搜索。'
                : '人工查到的结果用「人工查询登记」补进来，附上存证文件名，复核与分析时引用。'
            "
          >
            <Button v-if="recordFiltersActive" variant="outline" @click="resetRecordFilters">清除筛选</Button>
            <Button v-else @click="registerOpen = true">人工查询登记</Button>
          </EmptyState>

          <Table v-else class="table-fixed">
            <TableHeader>
              <TableRow class="bg-muted/50 hover:bg-muted/50">
                <TableHead scope="col" class="w-[128px] pl-5">登记时间</TableHead>
                <TableHead scope="col" class="w-[19%]">项目</TableHead>
                <TableHead scope="col" class="w-[16%]">企业</TableHead>
                <TableHead scope="col" class="w-[15%]">检索源</TableHead>
                <TableHead scope="col" class="pr-5">查到了什么</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow v-for="record in pagedRecords" :key="record.id" class="h-14 align-top transition-colors duration-150 hover:bg-muted/60">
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
          <div class="border-t border-border px-5 py-3">
            <Pagination :page="recordPage" :page-size="RECORD_PAGE_SIZE" :total="filteredRecords.length" class="text-xs" @change="(value) => (recordPage = value)" />
          </div>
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
