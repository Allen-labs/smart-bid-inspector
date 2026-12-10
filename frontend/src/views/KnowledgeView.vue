<script setup lang="ts">
/**
 * 知识库页：回答“这个手法怎么判断，依据是什么”。
 * 首屏为识别手法（左目录、右详情）；顶部一排切换：识别手法 / 法规 / 案例 / 术语。数据来自规则库与知识库的真实接口。
 * 规则集合已移至规则库页，此处仅通过特征与规则编号链接跳转。
 */
import { useQuery } from '@tanstack/vue-query'
import { BookOpen, ChevronRight, FileUp, RotateCcw, Search } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import KnowledgeCollectionDetail from '@/components/knowledge/KnowledgeCollectionDetail.vue'
import KnowledgeTechniqueDetail from '@/components/knowledge/KnowledgeTechniqueDetail.vue'
import { knowledgeLive as knowledgeSource } from '@/lib/data/knowledgeLive'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import AppShell from '@/layouts/AppShell.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import KnowledgeImportDialog from '@/components/knowledge/KnowledgeImportDialog.vue'
import KnowledgeDocuments from '@/components/knowledge/KnowledgeDocuments.vue'
import DocumentViewerHost from '@/components/project/DocumentViewerHost.vue'

type TabKind = 'technique' | 'regulation' | 'case' | 'term' | 'documents'

const route = useRoute()
const router = useRouter()

const TABS: ReadonlyArray<{ key: TabKind; label: string }> = [
  { key: 'technique', label: '识别手法' },
  { key: 'regulation', label: '法规' },
  { key: 'case', label: '案例' },
  { key: 'term', label: '术语' },
  { key: 'documents', label: '已导入文档' },
]

const activeTab = computed<TabKind>(() => {
  const q = String(route.query.tab ?? 'technique')
  return TABS.some((t) => t.key === q) ? (q as TabKind) : 'technique'
})

const keyword = ref(String(route.query.q ?? ''))
const selectedId = ref(String(route.query.id ?? ''))

const baseQuery = useQuery({
  queryKey: ['knowledge', 'base'],
  queryFn: () => knowledgeSource.getBase(),
  retry: false,
})

const base = computed(() => baseQuery.data.value)

const counts = computed<Record<TabKind, number>>(() => ({
  technique: base.value?.techniques.length ?? 0,
  regulation: base.value?.regulations.length ?? 0,
  case: base.value?.cases.length ?? 0,
  term: base.value?.terms.length ?? 0,
  // 已导入文档的数量由那个视图自己查，这里拿不到就不显示数字，避免摆一个错的
  documents: -1,
}))

const filteredTechniques = computed(() => {
  const list = base.value?.techniques ?? []
  const q = keyword.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(
    (item) =>
      item.name.toLowerCase().includes(q) ||
      item.aliases.some((a) => a.toLowerCase().includes(q)) ||
      item.summary.toLowerCase().includes(q) ||
      item.signals.some((s) => s.toLowerCase().includes(q)),
  )
})

const filteredRegulations = computed(() => {
  const list = base.value?.regulations ?? []
  const q = keyword.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(
    (item) =>
      item.title.toLowerCase().includes(q) ||
      item.article.toLowerCase().includes(q) ||
      item.summary.toLowerCase().includes(q) ||
      item.points.some((p) => p.toLowerCase().includes(q)),
  )
})

const filteredCases = computed(() => {
  const list = base.value?.cases ?? []
  const q = keyword.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(
    (item) =>
      item.title.toLowerCase().includes(q) ||
      item.industry.toLowerCase().includes(q) ||
      item.story.some((s) => s.toLowerCase().includes(q)),
  )
})

const filteredTerms = computed(() => {
  const list = base.value?.terms ?? []
  const q = keyword.value.trim().toLowerCase()
  if (!q) return list
  return list.filter(
    (item) =>
      item.name.toLowerCase().includes(q) ||
      item.definition.toLowerCase().includes(q),
  )
})

const currentListIds = computed<string[]>(() => {
  if (activeTab.value === 'technique') return filteredTechniques.value.map((i) => i.id)
  if (activeTab.value === 'regulation') return filteredRegulations.value.map((i) => i.id)
  if (activeTab.value === 'case') return filteredCases.value.map((i) => i.id)
  return filteredTerms.value.map((i) => i.id)
})

watch(
  [activeTab, currentListIds],
  () => {
    const ids = currentListIds.value
    if (ids.length === 0) {
      selectedId.value = ''
      return
    }
    if (!ids.includes(selectedId.value)) {
      selectedId.value = ids[0]!
    }
  },
  { immediate: true },
)

const selectedTechnique = computed(
  () => filteredTechniques.value.find((item) => item.id === selectedId.value) ?? null,
)
const selectedRegulation = computed(
  () => filteredRegulations.value.find((item) => item.id === selectedId.value) ?? null,
)
const selectedCase = computed(
  () => filteredCases.value.find((item) => item.id === selectedId.value) ?? null,
)
const selectedTerm = computed(
  () => filteredTerms.value.find((item) => item.id === selectedId.value) ?? null,
)

function switchTab(tab: TabKind, targetId?: string) {
  keyword.value = ''
  if (targetId) selectedId.value = targetId
  const query: Record<string, string> = { tab }
  if (targetId) query.id = targetId
  void router.replace({ path: '/knowledge', query })
}

function selectItem(id: string) {
  selectedId.value = id
  void router.replace({ path: '/knowledge', query: { tab: activeTab.value, id } })
}

const directoryTitle = computed(() => {
  if (activeTab.value === 'technique') return '识别手法'
  if (activeTab.value === 'regulation') return '法规目录'
  if (activeTab.value === 'case') return '典型情形'
  return '术语表'
})

/** 这个集合本身没有内容（不是搜索没命中）时的空态：如实说明现状，不写成“没有匹配” */
const EMPTY: Record<'case' | 'term', { title: string; description: string }> = {
  case: {
    title: '案例库还没有收录内容',
    description: '案例需要逐件整理生效裁判与处理决定，收录后可以从手法详情直接跳到对应案例。',
  },
  term: {
    title: '术语表还没有收录内容',
    description: '术语按监管口径统一整理，收录后在检索与问答里使用同一套定义。',
  },
}
const emptyTitle = computed(() => (activeTab.value in EMPTY ? EMPTY[activeTab.value as 'case' | 'term'].title : '这一类还没有内容'))
const emptyDescription = computed(() =>
  activeTab.value in EMPTY ? EMPTY[activeTab.value as 'case' | 'term'].description : '可以通过右上角「导入知识」补充条目。',
)

/** 导入知识的对话框：新建条目或从文件导入 */
const importOpen = ref(false)

const searchPlaceholder = computed(() => {
  if (activeTab.value === 'technique') return '搜索手法名称或识别信号'
  if (activeTab.value === 'regulation') return '搜索法规名称、条款或要点'
  if (activeTab.value === 'case') return '搜索案例标题、行业或经过'
  return '搜索术语名称或释义'
})
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <PageHeader title="知识库" description="围标串标各类手法的判断方法、所需数据、排除情形与法规依据；内容取自规则库与法规原文。">
        <template #actions>
          <Button variant="outline" @click="importOpen = true">
            <FileUp :size="15" :stroke-width="1.75" aria-hidden="true" />
            导入知识
          </Button>
        </template>
      </PageHeader>
      <!-- 顶部切换条：手法库 / 法规 / 案例 / 术语 + 搜索 -->
      <Panel class="p-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="inline-flex rounded-sm border border-border bg-muted/40 p-0.5">
            <button
              v-for="tab in TABS"
              :key="tab.key"
              type="button"
              class="inline-flex items-center gap-1.5 rounded-sm px-3.5 py-1.5 text-xs font-medium transition-colors"
              :class="
                activeTab === tab.key
                  ? 'bg-card text-primary shadow-card'
                  : 'text-muted-foreground hover:text-foreground'
              "
              @click="switchTab(tab.key)"
            >
              <span>{{ tab.label }}</span>
              <span v-if="counts[tab.key] >= 0" class="num text-[12px] opacity-80">{{ counts[tab.key] }}</span>
            </button>
          </div>

          <div v-if="activeTab !== 'documents'" class="flex flex-1 items-center justify-end gap-2 sm:flex-initial">
            <div class="relative w-full sm:w-72">
              <Search
                class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
                :stroke-width="1.75"
              />
              <Input
                v-model="keyword"
                type="search"
                :placeholder="searchPlaceholder"
                class="h-8 pl-8 text-xs"
              />
            </div>
            <Button
              v-if="keyword.trim()"
              size="sm"
              variant="outline"
              class="h-8 text-xs"
              @click="keyword = ''"
            >
              <RotateCcw class="size-3.5" :stroke-width="1.75" />
              清空
            </Button>
          </div>
        </div>
      </Panel>

      <!-- 已导入文档：导入的闭环终点，能打开原文、能删除 -->
      <Panel v-if="activeTab === 'documents'" title="已导入的文档" description="导入的文件在这里，按集合列出；打开原文逐字核对">
        <KnowledgeDocuments />
      </Panel>

      <!-- 加载骨架 -->
      <div v-else-if="baseQuery.isPending.value" class="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div class="panel space-y-2.5 p-4 lg:col-span-4">
          <Skeleton class="h-5 w-28" />
          <Skeleton v-for="n in 6" :key="n" class="h-16 w-full" />
        </div>
        <div class="panel space-y-4 p-5 lg:col-span-8">
          <Skeleton class="h-7 w-1/2" />
          <Skeleton class="h-4 w-3/4" />
          <Skeleton class="h-28 w-full" />
          <div class="grid grid-cols-2 gap-4">
            <Skeleton class="h-32 w-full" />
            <Skeleton class="h-32 w-full" />
          </div>
        </div>
      </div>

      <!-- 出错重试 -->
      <ErrorNotice
        v-else-if="baseQuery.isError.value"
        :error="baseQuery.error.value"
        @retry="baseQuery.refetch()"
      />

      <!-- 主体双栏：左目录 + 右详情 -->
      <div v-else-if="base" class="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <!-- 左侧目录 -->
        <div class="min-w-0 lg:col-span-5 xl:col-span-4">
          <Panel
            :title="directoryTitle"
            :description="`共 ${currentListIds.length} 条`"
            flush
          >
            <div v-if="currentListIds.length === 0" class="p-6">
              <EmptyState
                :icon="BookOpen"
                :title="keyword.trim() ? '没有找到匹配的条目' : emptyTitle"
                :description="keyword.trim() ? '可以更换关键词或清空搜索条件后重新浏览。' : emptyDescription"
              >
                <template #action>
                  <Button v-if="keyword.trim()" size="sm" variant="outline" @click="keyword = ''">
                    清空搜索
                  </Button>
                </template>
              </EmptyState>
            </div>

            <!-- 手法目录 -->
            <div v-else-if="activeTab === 'technique'" class="divide-y divide-border border-t border-border">
              <button
                v-for="item in filteredTechniques"
                :key="item.id"
                type="button"
                class="flex w-full items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors"
                :class="
                  selectedId === item.id
                    ? 'bg-primary-soft/70 text-primary'
                    : 'bg-card hover:bg-muted/50'
                "
                @click="selectItem(item.id)"
              >
                <div class="min-w-0 flex-1">
                  <div
                    class="truncate text-sm font-medium"
                    :class="selectedId === item.id ? 'text-primary' : 'text-foreground'"
                  >
                    {{ item.name }}
                  </div>
                  <div class="mt-1.5 flex flex-wrap items-center gap-1.5">
                    <span class="rounded-sm bg-muted px-1.5 py-0.5 text-[12px] tabular-nums text-muted-foreground">
                      {{ item.rules.length }} 条比对规则
                    </span>
                    <span v-if="item.regulations.length" class="text-[12px] text-muted-foreground/80">
                      有法规依据
                    </span>
                  </div>
                </div>
                <ChevronRight
                  class="size-4 shrink-0 text-muted-foreground"
                  :class="selectedId === item.id ? 'text-primary' : ''"
                  :stroke-width="1.75"
                />
              </button>
            </div>

            <!-- 法规目录 -->
            <div v-else-if="activeTab === 'regulation'" class="divide-y divide-border border-t border-border">
              <button
                v-for="item in filteredRegulations"
                :key="item.id"
                type="button"
                class="flex w-full items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors"
                :class="
                  selectedId === item.id
                    ? 'bg-primary-soft/70 text-primary'
                    : 'bg-card hover:bg-muted/50'
                "
                @click="selectItem(item.id)"
              >
                <div class="min-w-0 flex-1">
                  <div
                    class="truncate text-sm font-medium"
                    :class="selectedId === item.id ? 'text-primary' : 'text-foreground'"
                  >
                    {{ item.title }}
                  </div>
                  <div class="mt-1 text-xs text-muted-foreground">
                    {{ item.article }}
                  </div>
                </div>
                <ChevronRight
                  class="size-4 shrink-0 text-muted-foreground"
                  :class="selectedId === item.id ? 'text-primary' : ''"
                  :stroke-width="1.75"
                />
              </button>
            </div>

            <!-- 案例目录 -->
            <div v-else-if="activeTab === 'case'" class="divide-y divide-border border-t border-border">
              <button
                v-for="item in filteredCases"
                :key="item.id"
                type="button"
                class="flex w-full items-center justify-between gap-3 px-4 py-3.5 text-left transition-colors"
                :class="
                  selectedId === item.id
                    ? 'bg-primary-soft/70 text-primary'
                    : 'bg-card hover:bg-muted/50'
                "
                @click="selectItem(item.id)"
              >
                <div class="min-w-0 flex-1">
                  <div
                    class="line-clamp-2 text-sm font-medium"
                    :class="selectedId === item.id ? 'text-primary' : 'text-foreground'"
                  >
                    {{ item.title }}
                  </div>
                  <div class="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
                    <span class="num">{{ item.year }} 年</span>
                    <span>·</span>
                    <span>{{ item.industry }}</span>
                  </div>
                </div>
                <ChevronRight
                  class="size-4 shrink-0 text-muted-foreground"
                  :class="selectedId === item.id ? 'text-primary' : ''"
                  :stroke-width="1.75"
                />
              </button>
            </div>

            <!-- 术语目录 -->
            <div v-else class="divide-y divide-border border-t border-border">
              <button
                v-for="item in filteredTerms"
                :key="item.id"
                type="button"
                class="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors"
                :class="
                  selectedId === item.id
                    ? 'bg-primary-soft/70 text-primary'
                    : 'bg-card hover:bg-muted/50'
                "
                @click="selectItem(item.id)"
              >
                <span
                  class="truncate text-sm font-medium"
                  :class="selectedId === item.id ? 'text-primary' : 'text-foreground'"
                >
                  {{ item.name }}
                </span>
                <ChevronRight
                  class="size-4 shrink-0 text-muted-foreground"
                  :class="selectedId === item.id ? 'text-primary' : ''"
                  :stroke-width="1.75"
                />
              </button>
            </div>
          </Panel>
        </div>

        <!-- 右侧详情 -->
        <div class="min-w-0 lg:col-span-7 xl:col-span-8">
          <KnowledgeTechniqueDetail
            v-if="activeTab === 'technique'"
            :technique="selectedTechnique"
            :regulations="base.regulations"
            :cases="base.cases"
            @open-regulation="(id) => switchTab('regulation', id)"
            @open-case="(id) => switchTab('case', id)"
          />
          <KnowledgeCollectionDetail
            v-else
            :kind="activeTab"
            :regulation="selectedRegulation"
            :case-entry="selectedCase"
            :term="selectedTerm"
            :techniques="base.techniques"
            :terms="base.terms"
            @open-technique="(id) => switchTab('technique', id)"
            @open-term="(id) => switchTab('term', id)"
          />
        </div>
      </div>
    </div>
    <KnowledgeImportDialog v-model:open="importOpen" />
    <DocumentViewerHost />
  </AppShell>
</template>
