<script setup lang="ts">
/**
 * 知识库：本单位的知识底子。
 *
 * 主体是三类内部知识——项目文档（各项目沉淀下来的招标、投标、评标材料）、企业资料、内部制度；
 * 右侧一栏是随系统发布的法规原文，作为判断依据。规则库不在这一页：规则是系统怎么判，单独一页。
 *
 * 项目材料在分析跑完后自动沉淀；这一页可以选一个项目一键补齐，同一份材料只沉淀一次。
 * 列表分页，搜索走服务端，页面不会被拖长。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { BookOpen, CloudDownload, FileSearch, FileUp, LoaderCircle, Search } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import MiniBars from '@/components/common/MiniBars.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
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
import { COLLECTION_HINT, COLLECTION_LABEL, countsApi, documentApi, ingestApi, internalApi, type KnowledgePage } from '@/lib/data/knowledgeLive'
import { formatTime } from '@/lib/format'
import type { KnowledgeCollection, KnowledgeItem } from '@/lib/types/knowledge'

type TabKey = KnowledgeCollection | 'regulation'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const viewer = useDocumentViewer()

/** 四个分页签：三类内部知识 + 法规 */
const TABS: ReadonlyArray<{ key: TabKey; label: string; hint: string }> = [
  { key: 'document', label: '项目文档', hint: COLLECTION_HINT.document! },
  { key: 'company', label: '企业资料', hint: COLLECTION_HINT.company! },
  { key: 'policy', label: '内部制度', hint: COLLECTION_HINT.policy! },
  { key: 'regulation', label: '法规', hint: COLLECTION_HINT.regulation! },
]

const tabOf = (value: unknown): TabKey => (TABS.some((tab) => tab.key === value) ? (value as TabKey) : 'document')
const tab = computed<TabKey>(() => tabOf(route.query.tab))
const PAGE_SIZE = 20
const page = ref(Number(route.query.page ?? 1) || 1)
const keyword = ref(String(route.query.q ?? ''))
/** 项目文档按项目筛：选一个项目只看它沉淀的材料 */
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

/* ---------------------------------- 项目与沉淀 ---------------------------------- */

const projectsQuery = useProjects()
const projects = computed(() => projectsQuery.data.value ?? [])
const canIngest = computed(() => projects.value.length > 0)

const ingest = useMutation({
  mutationFn: (projectId: string) => ingestApi.run(projectId),
  onSuccess: (report) => {
    void queryClient.invalidateQueries({ queryKey: ['knowledge'] })
    toast.success(
      report.ingested
        ? `已沉淀 ${report.ingested} 份材料`
        : report.total
          ? '这个项目的材料都已在知识库里'
          : '这个项目还没有已解析的材料',
      { description: report.total ? `共 ${report.total} 份材料，已沉淀的不重复写入。` : '先在项目里上传材料并完成分析。' },
    )
  },
  onError: (error) => toast.error('沉淀失败', { description: errorText(error) }),
})

/** 默认选最近的项目：用户点“补齐材料”时才发请求 */
const ingestProject = ref('')
watch(
  projects,
  (list) => {
    if (ingestProject.value || !list.length) return
    // 默认选最近分析过的项目：它的材料最可能还没沉淀
    const latest = [...list].sort((a, b) => (b.last_analysis_at ?? '').localeCompare(a.last_analysis_at ?? ''))[0]
    ingestProject.value = latest?.id ?? list[0]!.id
  },
  { immediate: true },
)

/* ---------------------------------- 导入与打开 ---------------------------------- */

const importOpen = ref(false)

function openItem(item: KnowledgeItem) {
  if (item.collection !== 'document') return
  // 项目文档条目带原件：按知识条目的取件地址打开，阅读器不用再认材料编号
  viewer.show({
    documentId: item.id,
    url: `/api/knowledge/items/${item.id}/file`,
    title: item.title,
    fileName: item.title,
    page: null,
  })
}

const statLine = computed(() => {
  const rows = countsQuery.data.value ?? []
  const sum = (keys: string[]) => rows.filter((row) => keys.includes(row.key)).reduce((s, row) => s + row.count, 0)
  // 法规库随系统装入 20 部、115 条原文；知识库里的法规条目是 19 部（其中 1 部已废止）
  return { internal: sum(['document', 'company', 'policy']), regulation: sum(['regulation']), clauses: 115 }
})

const countFor = (key: string): number => countsQuery.data.value?.find((row) => row.key === key)?.count ?? 0

const collectionStats = computed<StatBandItem[]>(() => [
  { key: 'document', label: '项目文档', value: countFor('document'), unit: '条', tone: 'primary' },
  { key: 'company', label: '企业资料', value: countFor('company'), unit: '条' },
  { key: 'policy', label: '内部制度', value: countFor('policy'), unit: '条' },
  { key: 'regulation', label: '法规', value: statLine.value.regulation, unit: '部', hint: `${statLine.value.clauses} 条原文` },
])

const COLLECTION_TONE: Record<string, string> = { document: 'brand', company: 'watch', policy: 'ok', regulation: 'suspect' }
const collectionBars = computed(() =>
  TABS.map((item) => ({
    label: item.label,
    value: item.key === 'regulation' ? statLine.value.regulation : countFor(item.key),
    tone: (COLLECTION_TONE[item.key] ?? 'brand') as 'brand' | 'watch' | 'ok' | 'suspect',
    active: tab.value === item.key,
    hint: `${item.label}：${item.key === 'regulation' ? statLine.value.regulation : countFor(item.key)} 条`,
  })),
)
function onPickCollection(label: string): void {
  const found = TABS.find((item) => item.label === label)
  if (found) switchTab(found.key)
}
</script>

<template>
  <AppShell>
    <div class="flex flex-col gap-4">
      <PageHeader
        title="知识库"
        description="本单位的知识底子：项目文档、企业资料与内部制度持续沉淀；法规原文作为判断依据。"
      >
        <template #actions>
          <Button variant="outline" @click="importOpen = true">
            <FileUp :size="15" :stroke-width="1.75" aria-hidden="true" />
            导入知识
          </Button>
        </template>
      </PageHeader>

      <StatBand :items="collectionStats" />

      <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
        <!-- 左：知识构成 + 材料沉淀 -->
        <div class="flex min-w-0 flex-col gap-4 xl:col-span-3">
          <Panel title="知识构成" description="点一下切换分类">
            <MiniBars :rows="collectionBars" clickable @select="onPickCollection" />
            <p class="mt-3 border-t border-border pt-3 text-xs leading-[1.65] text-muted-foreground">
              法规随系统装入，共 20 部、115 条原文；知识库内 19 部，其中 1 部已废止仍可查阅。
            </p>
          </Panel>

          <Panel title="材料沉淀" description="分析完成后自动进库，同一份只沉淀一次">
            <div class="flex flex-col gap-2.5">
              <Select v-model="ingestProject">
                <SelectTrigger class="h-9 w-full text-[13px]">
                  <SelectValue placeholder="选择项目" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="project in projects" :key="project.id" :value="project.id">{{ project.name }}</SelectItem>
                </SelectContent>
              </Select>
              <Button size="sm" :disabled="!canIngest || !ingestProject || ingest.isPending.value" @click="ingest.mutate(ingestProject)">
                <LoaderCircle v-if="ingest.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
                <CloudDownload v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
                {{ ingest.isPending.value ? '正在沉淀…' : '补齐材料' }}
              </Button>
            </div>
          </Panel>
        </div>

        <!-- 右：分页签 + 搜索 + 列表 -->
        <div class="flex min-w-0 flex-col gap-4 xl:col-span-9">
          <Panel class="px-4 py-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div class="inline-flex rounded-sm border border-border bg-muted/40 p-0.5">
                <button
                  v-for="item in TABS"
                  :key="item.key"
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-sm px-3.5 py-1.5 text-xs font-medium transition-colors"
                  :class="tab === item.key ? 'bg-card text-primary shadow-card' : 'text-muted-foreground hover:text-foreground'"
                  @click="switchTab(item.key)"
                >
                  {{ item.label }}
                  <span v-if="countOf(item.key) !== null" class="num text-[12px] opacity-80">{{ countOf(item.key) }}</span>
                </button>
              </div>

              <div class="flex flex-1 items-center justify-end gap-2 sm:flex-initial">
                <Select v-if="tab === 'document'" v-model="projectFilter">
                  <SelectTrigger class="h-8 w-[220px] text-xs">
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
            </div>
            <p class="mt-2.5 text-xs leading-5 text-muted-foreground">{{ TABS.find((item) => item.key === tab)?.hint }}</p>
          </Panel>

          <Panel :title="TABS.find((item) => item.key === tab)?.label ?? ''" :description="`共 ${total} 条`" flush>
            <div v-if="listQuery.isPending.value" class="space-y-2.5 p-5">
              <Skeleton v-for="n in 6" :key="n" class="h-12 w-full" />
            </div>
            <div v-else-if="listQuery.isError.value" class="p-5">
              <ErrorNotice :error="listQuery.error.value" @retry="listQuery.refetch()" />
            </div>

            <template v-else-if="items.length">
              <ul class="divide-y divide-border border-t border-border">
                <li v-for="item in items" :key="item.id">
                  <button
                    type="button"
                    class="flex w-full items-start gap-4 px-5 py-3 text-left transition-colors hover:bg-muted/50"
                    :class="item.collection === 'document' ? 'cursor-pointer' : 'cursor-default'"
                    @click="openItem(item)"
                  >
                    <span class="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-sm bg-muted text-muted-foreground">
                      <FileSearch :size="15" :stroke-width="1.75" aria-hidden="true" />
                    </span>
                    <span class="min-w-0 flex-1">
                      <span class="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                        <span class="text-[13px] font-medium text-foreground">{{ item.title }}</span>
                        <span v-if="item.project_name" class="rounded-full bg-primary-soft px-2 py-px text-[12px] text-primary">{{ item.project_name }}</span>
                      </span>
                      <span class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
                        <span>{{ COLLECTION_LABEL[item.collection] ?? item.collection }}</span>
                        <template v-if="item.source && item.collection !== 'document'"><span aria-hidden="true">·</span><span class="truncate">{{ item.source }}</span></template>
                        <template v-if="item.status === 'deprecated'"><span aria-hidden="true">·</span><span class="text-grade-pending">已废止</span></template>
                        <template v-if="item.effective_from"><span aria-hidden="true">·</span><span class="num">生效 {{ item.effective_from }}</span></template>
                        <template v-if="item.updated_at"><span aria-hidden="true">·</span><span class="num">{{ formatTime(item.updated_at) }}</span></template>
                      </span>
                    </span>
                    <span v-if="item.collection === 'document'" class="shrink-0 self-center text-xs font-medium text-primary">打开原文</span>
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
                :title="keyword.trim() ? '没有找到匹配的条目' : `还没有${TABS.find((item) => item.key === tab)?.label}`"
                :description="
                  keyword.trim()
                    ? '可以更换关键词或清空搜索条件后重新浏览。'
                    : tab === 'document'
                      ? '项目材料在分析跑完后自动沉淀进这里；也可以在上方选一个项目，点“补齐材料”。'
                      : tab === 'company'
                        ? '企业资料来自检索补证或人工导入；导入后可在项目分析里作为主体关联的底稿。'
                        : tab === 'policy'
                          ? '本单位的采购管理办法、复核口径可以导入到这里，检索与问答会引用它们。'
                          : '法规随系统装入，升级后条目会补齐。'
                "
              >
                <Button v-if="keyword.trim()" size="sm" variant="outline" @click="keyword = ''">清空搜索</Button>
                <Button v-else-if="tab !== 'document'" size="sm" @click="importOpen = true">导入知识</Button>
              </EmptyState>
            </div>
          </Panel>
        </div>
      </div>
    </div>

    <KnowledgeImportDialog v-model:open="importOpen" />
    <DocumentViewerHost />
  </AppShell>
</template>
