<script setup lang="ts">
/**
 * 知识库：项目文档、企业资料、内部制度与法规的统一入口。
 * 顶部四类知识横向总览；项目文档在分析后自动入库，也可以选择项目手动同步。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { BookOpen, Building2, CloudDownload, FileSearch, FileText, FileUp, LoaderCircle, ScrollText, Search } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import Panel from '@/components/common/Panel.vue'
import KnowledgeImportDialog from '@/components/knowledge/KnowledgeImportDialog.vue'
import DocumentViewerHost from '@/components/project/DocumentViewerHost.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Pagination } from '@/components/ui/pagination'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'
import { useProjects } from '@/composables/useData'
import AppShell from '@/layouts/AppShell.vue'
import { errorText } from '@/lib/api'
import { COLLECTION_HINT, COLLECTION_LABEL, companyApi, countsApi, documentApi, ingestApi, internalApi, type KnowledgePage } from '@/lib/data/knowledgeLive'
import { formatTime } from '@/lib/format'
import type { KnowledgeCollection, KnowledgeItem } from '@/lib/types/knowledge'

type TabKey = KnowledgeCollection | 'regulation'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const viewer = useDocumentViewer()

const TABS: ReadonlyArray<{ key: TabKey; label: string; hint: string; icon: typeof FileText; tone: string }> = [
  { key: 'document', label: '项目文档', hint: COLLECTION_HINT.document!, icon: FileText, tone: 'bg-[#edf3fc] text-[#2f5bd8]' },
  { key: 'company', label: '企业资料', hint: COLLECTION_HINT.company!, icon: Building2, tone: 'bg-[#e8f6f2] text-[#0f7a63]' },
  { key: 'policy', label: '内部制度', hint: COLLECTION_HINT.policy!, icon: ScrollText, tone: 'bg-[#f7f0e4] text-[#9a6412]' },
  { key: 'regulation', label: '法规', hint: COLLECTION_HINT.regulation!, icon: BookOpen, tone: 'bg-[#eef0fb] text-[#5b56b6]' },
]

const tabOf = (value: unknown): TabKey => (TABS.some((item) => item.key === value) ? (value as TabKey) : 'document')
const tab = computed<TabKey>(() => tabOf(route.query.tab))
const PAGE_SIZE = 20
const page = ref(Number(route.query.page ?? 1) || 1)
const keyword = ref(String(route.query.q ?? ''))
const projectFilter = ref('all')

function switchTab(next: TabKey) {
  page.value = 1
  keyword.value = ''
  projectFilter.value = 'all'
  void router.replace({ path: '/knowledge', query: { tab: next } })
}

watch([page, keyword, projectFilter], () => {
  const query: Record<string, string> = { tab: tab.value }
  if (page.value > 1) query.page = String(page.value)
  if (keyword.value.trim()) query.q = keyword.value.trim()
  void router.replace({ path: '/knowledge', query })
})

/* ---------------------------------- 条数 ---------------------------------- */

const countsQuery = useQuery({ queryKey: ['knowledge', 'counts'], queryFn: () => countsApi.get(), retry: false })
const countOf = (key: TabKey): number | null => countsQuery.data.value?.find((row) => row.key === key)?.count ?? null

/* ---------------------------------- 列表 ---------------------------------- */

const listQuery = useQuery({
  queryKey: computed(() => ['knowledge', 'list', tab.value, page.value, keyword.value.trim(), projectFilter.value]),
  queryFn: async (): Promise<KnowledgePage> => {
    const params = { page: page.value, page_size: PAGE_SIZE, q: keyword.value.trim() || undefined }
    if (tab.value === 'document') return documentApi.list({ ...params, project_id: projectFilter.value === 'all' ? undefined : projectFilter.value })
    if (tab.value === 'regulation') return internalApi.list('regulation', { ...params, includeDeprecated: true })
    return internalApi.list(tab.value, params)
  },
  retry: false,
})

const items = computed<KnowledgeItem[]>(() => listQuery.data.value?.items ?? [])
const total = computed(() => listQuery.data.value?.total ?? 0)
const activeTab = computed(() => TABS.find((item) => item.key === tab.value) ?? TABS[0]!)

/* ---------------------------------- 项目与同步 ---------------------------------- */

const projectsQuery = useProjects()
const projects = computed(() => projectsQuery.data.value ?? [])
const canSync = computed(() => projects.value.length > 0)

const ingest = useMutation({
  mutationFn: (projectId: string) => ingestApi.run(projectId),
  onSuccess: (report) => {
    void queryClient.invalidateQueries({ queryKey: ['knowledge'] })
    toast.success(
      report.ingested ? `已同步 ${report.ingested} 份项目材料` : report.total ? '该项目材料已全部在知识库中' : '该项目还没有可同步的材料',
      { description: report.total ? `共 ${report.total} 份材料，已存在的不重复写入。` : '请先在项目里上传材料并完成分析。' },
    )
  },
  onError: (error) => toast.error('同步失败', { description: errorText(error) }),
})

const companyImport = useMutation({
  mutationFn: () => companyApi.importSnapshots(),
  onSuccess: (result) => {
    void queryClient.invalidateQueries({ queryKey: ['knowledge'] })
    if (result.imported) {
      toast.success(`已导入 ${result.imported} 条企业资料`, { description: `来源为项目上传的企业信息快照，已存在 ${result.skipped} 条未重复写入。` })
    } else if (result.total) {
      toast.success('企业资料已是最新', { description: `已扫描 ${result.total} 条企业记录，均已入库。` })
    } else {
      toast.info('还没有可导入的企业快照', { description: '在项目材料中上传企业信息快照 CSV 后再导入。' })
    }
  },
  onError: (error) => toast.error('导入企业资料失败', { description: errorText(error) }),
})

const ingestProject = ref('')
watch(
  projects,
  (list) => {
    if (ingestProject.value || !list.length) return
    const latest = [...list].sort((a, b) => (b.last_analysis_at ?? '').localeCompare(a.last_analysis_at ?? ''))[0]
    ingestProject.value = latest?.id ?? list[0]!.id
  },
  { immediate: true },
)

/* ---------------------------------- 导入与打开 ---------------------------------- */

const importOpen = ref(false)

function openItem(item: KnowledgeItem) {
  if (item.collection !== 'document') return
  viewer.show({
    documentId: item.id,
    url: `/api/knowledge/items/${item.id}/file`,
    title: item.title,
    fileName: item.title,
    page: null,
  })
}
</script>

<template>
  <AppShell>
    <div class="flex flex-col gap-5">
      <PageHeader title="知识库" description="项目文档、企业资料、内部制度与法规统一沉淀，作为分析与检索的依据。">
        <template #actions>
          <Button v-if="tab === 'company'" variant="outline" :disabled="companyImport.isPending.value" @click="companyImport.mutate()">
            <LoaderCircle v-if="companyImport.isPending.value" :size="15" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <Building2 v-else :size="15" :stroke-width="1.75" aria-hidden="true" />
            {{ companyImport.isPending.value ? '正在导入…' : '从企业快照导入' }}
          </Button>
          <Button :variant="tab === 'company' ? 'outline' : 'default'" @click="importOpen = true">
            <FileUp :size="15" :stroke-width="1.75" aria-hidden="true" />
            导入知识
          </Button>
        </template>
      </PageHeader>

      <!-- 四类知识横向总览：不再用左侧窄框 -->
      <section class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label="知识分类总览">
        <button
          v-for="item in TABS"
          :key="item.key"
          type="button"
          class="panel group flex min-w-0 items-start gap-3.5 px-4 py-4 text-left transition-all duration-150"
          :class="tab === item.key ? 'border-primary/50 bg-[#f5f9ff] shadow-[0_8px_22px_rgba(30,91,163,0.10)]' : 'hover:border-line-strong hover:bg-muted/20'"
          :aria-pressed="tab === item.key"
          @click="switchTab(item.key)"
        >
          <span class="flex size-10 shrink-0 items-center justify-center rounded-lg" :class="item.tone">
            <component :is="item.icon" :size="19" :stroke-width="1.75" aria-hidden="true" />
          </span>
          <span class="min-w-0 flex-1">
            <span class="flex items-baseline justify-between gap-2">
              <span class="text-[13px] font-semibold text-foreground">{{ item.label }}</span>
              <span class="num text-[26px] leading-none font-semibold tracking-tight" :class="tab === item.key ? 'text-primary' : 'text-foreground'">
                {{ countOf(item.key) ?? '—' }}
              </span>
            </span>
            <span class="mt-1.5 block line-clamp-2 text-[12px] leading-[1.65] text-muted-foreground">{{ item.hint }}</span>
          </span>
        </button>
      </section>

      <!-- 同步项目材料：一条横向工作带，不占独立窄栏 -->
      <section v-if="tab === 'document'" class="panel flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
        <div class="flex min-w-0 items-center gap-2.5">
          <span class="flex size-8 shrink-0 items-center justify-center rounded-md bg-primary-soft text-primary">
            <CloudDownload :size="16" :stroke-width="1.75" aria-hidden="true" />
          </span>
          <div class="min-w-0">
            <p class="text-[13px] font-medium text-foreground">从项目同步材料</p>
            <p class="mt-0.5 text-xs text-muted-foreground">分析完成后材料会自动入库；这里可手动补齐指定项目，同一份材料不会重复写入。</p>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <Select v-model="ingestProject">
            <SelectTrigger class="h-9 w-[240px] max-w-full text-[13px]" aria-label="选择要同步的项目">
              <SelectValue placeholder="选择项目" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="project in projects" :key="project.id" :value="project.id">{{ project.name }}</SelectItem>
            </SelectContent>
          </Select>
          <Button size="sm" :disabled="!canSync || !ingestProject || ingest.isPending.value" @click="ingest.mutate(ingestProject)">
            <LoaderCircle v-if="ingest.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <CloudDownload v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
            {{ ingest.isPending.value ? '正在同步…' : '同步项目材料' }}
          </Button>
        </div>
      </section>

      <!-- 列表主区 -->
      <Panel :title="activeTab.label" :description="`共 ${total} 条 · ${activeTab.hint}`" flush>
        <template #actions>
          <div class="flex flex-wrap items-center gap-2">
            <Select v-if="tab === 'document'" v-model="projectFilter">
              <SelectTrigger class="h-8 w-[220px] max-w-full text-xs" aria-label="按项目筛选">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">全部项目</SelectItem>
                <SelectItem v-for="project in projects" :key="project.id" :value="project.id">{{ project.name }}</SelectItem>
              </SelectContent>
            </Select>
            <div class="relative w-full sm:w-64">
              <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" :stroke-width="1.75" />
              <Input v-model="keyword" type="search" placeholder="按标题搜索" class="h-8 pl-8 text-xs" />
            </div>
          </div>
        </template>

        <div class="border-t border-border">
          <div v-if="listQuery.isPending.value" class="space-y-2.5 p-5">
            <Skeleton v-for="n in 6" :key="n" class="h-12 w-full" />
          </div>
          <div v-else-if="listQuery.isError.value" class="p-5">
            <ErrorNotice :error="listQuery.error.value" @retry="listQuery.refetch()" />
          </div>

          <template v-else-if="items.length">
            <ul class="divide-y divide-border">
              <li v-for="item in items" :key="item.id">
                <button
                  type="button"
                  class="flex w-full items-start gap-4 px-5 py-3.5 text-left transition-colors hover:bg-muted/40"
                  :class="item.collection === 'document' ? 'cursor-pointer' : 'cursor-default'"
                  @click="openItem(item)"
                >
                  <span class="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground">
                    <FileSearch :size="16" :stroke-width="1.75" aria-hidden="true" />
                  </span>
                  <span class="min-w-0 flex-1">
                    <span class="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                      <span class="text-[13px] font-medium text-foreground">{{ item.title }}</span>
                      <span v-if="item.project_name" class="rounded-full bg-primary-soft px-2 py-px text-[12px] text-primary">{{ item.project_name }}</span>
                    </span>
                    <span class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
                      <span>{{ COLLECTION_LABEL[item.collection] ?? item.collection }}</span>
                      <template v-if="item.source"><span aria-hidden="true">·</span><span class="truncate">{{ item.source }}</span></template>
                      <template v-if="item.status === 'deprecated'"><span aria-hidden="true">·</span><span class="text-grade-pending">已废止</span></template>
                      <template v-if="item.effective_from"><span aria-hidden="true">·</span><span class="num">生效 {{ item.effective_from }}</span></template>
                      <template v-if="item.updated_at"><span aria-hidden="true">·</span><span class="num">{{ formatTime(item.updated_at) }}</span></template>
                    </span>
                  </span>
                  <span v-if="item.collection === 'document'" class="shrink-0 self-center text-xs font-medium text-primary">打开原文</span>
                  <span v-else class="shrink-0 self-center text-xs text-muted-foreground">已发布</span>
                </button>
              </li>
            </ul>
            <div class="border-t border-border px-5 py-3">
              <Pagination :page="page" :page-size="PAGE_SIZE" :total="total" class="text-xs" @change="(value) => (page = value)" />
            </div>
          </template>

          <div v-else class="p-6">
            <EmptyState
              :icon="BookOpen"
              :title="keyword.trim() ? '没有找到匹配的条目' : `还没有${activeTab.label}`"
              :description="
                keyword.trim()
                  ? '可以更换关键词或清空搜索条件后重新浏览。'
                  : tab === 'document'
                    ? '项目材料在分析完成后自动入库；也可以在上方选择项目并同步材料。'
                    : tab === 'company'
                      ? '点击右上角“从企业快照导入”，把项目上传的企业信息快照导入为企业资料，供关联分析检索引用。'
                      : tab === 'policy'
                        ? '本单位的采购管理办法、复核口径可以导入到这里，检索与问答会引用它们。'
                        : '法规随系统装入，升级后条目会补齐。'
              "
            >
              <Button v-if="keyword.trim()" size="sm" variant="outline" @click="keyword = ''">清空搜索</Button>
              <Button v-else-if="tab === 'company'" size="sm" :disabled="companyImport.isPending.value" @click="companyImport.mutate()">
                <Building2 :size="14" :stroke-width="1.75" aria-hidden="true" />
                从企业快照导入
              </Button>
              <Button v-else-if="tab !== 'document'" size="sm" @click="importOpen = true">导入知识</Button>
            </EmptyState>
          </div>
        </div>
      </Panel>
    </div>

    <KnowledgeImportDialog v-model:open="importOpen" />
    <DocumentViewerHost />
  </AppShell>
</template>