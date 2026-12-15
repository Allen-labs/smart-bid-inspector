<script setup lang="ts">
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { ArrowUpRight, FolderKanban, MessageCircleQuestion, MoreHorizontal, Plus, Search, Trash2, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import PageHeader from '@/components/common/PageHeader.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import Panel from '@/components/common/Panel.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Segmented, type SegmentOption } from '@/components/ui/segmented'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAuth } from '@/composables/useAuth'
import { useProjects } from '@/composables/useData'
import { errorText } from '@/lib/api'
import { openAssistant } from '@/lib/assistantBridge'
import { projectsApi } from '@/lib/api/project'
import { toast } from 'vue-sonner'
import AppShell from '@/layouts/AppShell.vue'
import { formatTime } from '@/lib/format'
import { PROJECT_STATUS, gradeRank, industryName } from '@/lib/grades'
import type { ProjectCard, ProjectStatus } from '@/lib/types/analysis'

const VALID_STATUSES: readonly ProjectStatus[] = ['running', 'reviewing', 'missing_data', 'done', 'preparing']

const route = useRoute()
const router = useRouter()

const { data, isPending, error, refetch } = useProjects()
const allProjects = computed<ProjectCard[]>(() => data.value ?? [])

function parseStatus(raw: unknown): 'all' | ProjectStatus {
  const value = typeof raw === 'string' ? raw : ''
  return VALID_STATUSES.includes(value as ProjectStatus) ? (value as ProjectStatus) : 'all'
}

const activeStatus = ref<'all' | ProjectStatus>(parseStatus(route.query.status))
const keyword = ref(typeof route.query.q === 'string' ? route.query.q : '')

const auth = useAuth()
const canConfigure = computed(() => auth.has('project.configure'))
const queryClient = useQueryClient()

/** 问智能体：从列表直接带这个项目的上下文打开面板 */
function askAgent(item: ProjectCard) {
  openAssistant({ projectId: item.id })
}

/* ---------------- 删除项目：二次确认 ---------------- */
const pendingDelete = ref<ProjectCard | null>(null)
const confirmName = ref('')
const canDelete = computed(
  () => Boolean(pendingDelete.value) && confirmName.value.trim() === pendingDelete.value!.name.trim(),
)
function closeDelete() {
  pendingDelete.value = null
  confirmName.value = ''
}

const removeProject = useMutation({
  mutationFn: () => projectsApi.remove(pendingDelete.value!.id),
  onSuccess: () => {
    const name = pendingDelete.value?.name ?? ''
    const id = pendingDelete.value?.id ?? ''
    closeDelete()
    if (id) {
      for (const key of ['project', 'materials', 'analysis', 'runs', 'progress', 'report', 'tender-check']) {
        queryClient.removeQueries({ queryKey: [key, id] })
      }
    }
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
    void queryClient.invalidateQueries({ queryKey: ['overview'] })
    toast.success(`已删除「${name}」`, { description: '材料、投标人与历次分析记录已一并清除。' })
  },
  onError: (error) => toast.error('删除失败', { description: errorText(error) }),
})

watch(
  () => route.query.status,
  (val) => {
    const parsed = parseStatus(val)
    if (parsed !== activeStatus.value) activeStatus.value = parsed
  },
)

watch(activeStatus, (next) => {
  const current = parseStatus(route.query.status)
  if (next === current) return
  const query = { ...route.query }
  if (next === 'all') delete query.status
  else query.status = next
  void router.replace({ path: '/projects', query })
})

const statusCounts = computed(() => {
  const counts: Record<ProjectStatus, number> = {
    preparing: 0,
    running: 0,
    reviewing: 0,
    missing_data: 0,
    done: 0,
  }
  for (const item of allProjects.value) counts[item.status] += 1
  return counts
})

const projectStats = computed<StatBandItem[]>(() => {
  const all = allProjects.value
  const risky = all.filter((item) => item.grade === '重点核查' || item.grade === '疑似异常').length
  const severe = all.filter((item) => item.grade === '重点核查').length
  return [
    { label: '全部项目', value: all.length, unit: '个', tone: 'primary' },
    { label: '需要优先处理', value: risky, unit: '个', tone: risky ? 'high' : 'muted', hint: severe ? `其中重点核查 ${severe} 个` : undefined },
    { label: '待复核', value: statusCounts.value.reviewing, unit: '个', tone: statusCounts.value.reviewing ? 'suspect' : 'muted' },
    { label: '已完成', value: statusCounts.value.done, unit: '个', tone: 'ok' },
    { label: '分析中', value: statusCounts.value.running, unit: '个' },
  ]
})

const summaryText = computed(() => {
  const total = allProjects.value.length
  const reviewing = statusCounts.value.reviewing
  const missing = statusCounts.value.missing_data
  const risky = allProjects.value.filter((item) => item.grade === '重点核查' || item.grade === '疑似异常').length
  return `共 ${total} 个项目 · ${risky} 个需要优先处理 · ${reviewing} 个待复核 · ${missing} 个待补数据`
})

const filterOptions = computed<SegmentOption[]>(() => [
  { value: 'all', label: '全部', count: allProjects.value.length },
  { value: 'running', label: PROJECT_STATUS.running, count: statusCounts.value.running },
  { value: 'reviewing', label: PROJECT_STATUS.reviewing, count: statusCounts.value.reviewing },
  { value: 'missing_data', label: PROJECT_STATUS.missing_data, count: statusCounts.value.missing_data },
  { value: 'done', label: PROJECT_STATUS.done, count: statusCounts.value.done },
  { value: 'preparing', label: PROJECT_STATUS.preparing, count: statusCounts.value.preparing },
])

function timeValue(iso: string | null): number {
  if (!iso) return 0
  const ms = new Date(iso).getTime()
  return Number.isNaN(ms) ? 0 : ms
}

const filteredProjects = computed<ProjectCard[]>(() => {
  const q = keyword.value.trim().toLowerCase()
  return allProjects.value
    .filter((item) => {
      if (activeStatus.value !== 'all' && item.status !== activeStatus.value) return false
      if (q && !item.name.toLowerCase().includes(q)) return false
      return true
    })
    .sort((a, b) => {
      const rankDiff = gradeRank(a.grade) - gradeRank(b.grade)
      if (rankDiff !== 0) return rankDiff
      const analysisDiff = timeValue(b.last_analysis_at) - timeValue(a.last_analysis_at)
      if (analysisDiff !== 0) return analysisDiff
      return timeValue(b.created_at) - timeValue(a.created_at)
    })
})

const STATUS_DOT: Record<ProjectStatus, string> = {
  running: 'bg-primary animate-pulse',
  reviewing: 'bg-grade-suspect-solid',
  missing_data: 'bg-grade-watch-solid',
  done: 'bg-grade-ok-solid',
  preparing: 'bg-grade-pending-solid',
}

const STATUS_TEXT: Record<ProjectStatus, string> = {
  running: 'text-primary font-medium',
  reviewing: 'text-grade-suspect font-medium',
  missing_data: 'text-grade-watch',
  done: 'text-grade-ok',
  preparing: 'text-muted-foreground',
}

/** 行首引导条：按风险等级取色，已完成且未发现异常的用绿；与分析页、总览同一套语义 */

function openProject(item: ProjectCard) {
  void router.push(`/projects/${item.id}`)
}

function resetFilters() {
  activeStatus.value = 'all'
  keyword.value = ''
}
</script>

<template>
  <AppShell>
    <PageHeader title="项目" description="每一次招标的全部材料与分析结论；按风险等级与最近分析时间排序。">
      <template #actions>
        <Button @click="router.push('/projects/new')">
          <Plus :size="16" :stroke-width="1.75" />
          新建项目
        </Button>
      </template>
      <template #meta>
        <p class="text-xs text-muted-foreground tabular-nums">
          <template v-if="isPending">
            <Skeleton class="inline-block h-4 w-56 align-middle" />
          </template>
          <template v-else>{{ summaryText }}</template>
        </p>
      </template>
    </PageHeader>

    <StatBand class="mb-4" :items="projectStats" />

    <Panel flush>
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3">
        <Segmented v-model="activeStatus" :options="filterOptions" class="max-w-full overflow-x-auto" />
        <div class="relative w-64 max-w-full">
          <Search
            :size="15"
            :stroke-width="1.75"
            class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            v-model="keyword"
            placeholder="按项目名搜索"
            class="h-8 pr-8 pl-8 text-[13px]"
            aria-label="按项目名搜索"
          />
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
      </div>

      <ErrorNotice v-if="error" class="m-5" :error="error" @retry="refetch()" />

      <EmptyState
        v-else-if="!isPending && filteredProjects.length === 0"
        class="m-5 border-none"
        :icon="FolderKanban"
        :title="
          keyword.trim()
            ? `没有名称包含「${keyword.trim()}」的项目`
            : activeStatus !== 'all'
              ? `当前「${PROJECT_STATUS[activeStatus]}」下没有项目`
              : '还没有项目'
        "
        :description="
          keyword.trim()
            ? '换一个关键词，或清空搜索查看全部项目。'
            : activeStatus !== 'all'
              ? '可以切换其他状态筛选，或查看全部项目。'
              : '新建一个项目并上传招标与投标文件，即可开始围标串标风险分析。'
        "
      >
        <Button v-if="keyword.trim() || activeStatus !== 'all'" variant="outline" @click="resetFilters">
          查看全部项目
        </Button>
        <Button v-else @click="router.push('/projects/new')">
          <Plus :size="16" :stroke-width="1.75" />
          新建项目
        </Button>
      </EmptyState>

      <Table v-else>
        <TableCaption class="sr-only">项目列表</TableCaption>
        <TableHeader>
          <TableRow class="bg-muted/50 hover:bg-muted/50">
            <TableHead scope="col" class="pl-5">项目名</TableHead>
            <TableHead scope="col" class="w-32">行业</TableHead>
            <TableHead scope="col" class="w-24">经办人</TableHead>
            <TableHead scope="col" class="w-24 text-right">投标人数</TableHead>
            <TableHead scope="col" class="w-40">风险等级</TableHead>
            <TableHead scope="col" class="w-16 text-right">线索</TableHead>
            <TableHead scope="col" class="w-36">最近分析</TableHead>
            <TableHead scope="col" class="w-28">状态</TableHead>
            <TableHead scope="col" class="w-20 pr-5 text-right">操作</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <template v-if="isPending">
            <TableRow v-for="row in 6" :key="row" class="h-14">
              <TableCell class="pl-5">
                <Skeleton class="h-4 w-64" />
                <Skeleton class="mt-1.5 h-3 w-40" />
              </TableCell>
              <TableCell><Skeleton class="h-4 w-20" /></TableCell>
              <TableCell><Skeleton class="h-4 w-14" /></TableCell>
              <TableCell class="text-right"><Skeleton class="ml-auto h-4 w-8" /></TableCell>
              <TableCell><Skeleton class="h-5 w-24 rounded-full" /></TableCell>
              <TableCell class="text-right"><Skeleton class="ml-auto h-4 w-6" /></TableCell>
              <TableCell><Skeleton class="h-4 w-28" /></TableCell>
              <TableCell class="pr-5"><Skeleton class="ml-auto h-4 w-12" /></TableCell>
            </TableRow>
          </template>
          <TableRow
            v-for="item in filteredProjects"
            v-else
            :key="item.id"
            class="group h-14 cursor-pointer transition-colors duration-150 hover:bg-muted/60"
            tabindex="0"
            @click="openProject(item)"
            @keydown.enter.prevent="openProject(item)"
          >
            <TableCell class="relative max-w-0 pl-5">
              <!-- 行首的风险色引导条：让“哪几行最要紧”在扫视时先跳出来 -->
              <RouterLink
                :to="`/projects/${item.id}`"
                class="block truncate font-medium text-foreground transition-colors duration-150 group-hover:text-primary"
                :title="item.name"
                @click.stop
              >
                {{ item.name }}
              </RouterLink>
              <p class="mt-0.5 truncate text-xs text-muted-foreground">
                {{ [item.procurement_mode, item.group].filter(Boolean).join(' · ') }}
              </p>
            </TableCell>
            <TableCell class="text-[13px] text-muted-foreground">
              {{ industryName(item.industry, item.industry_name) }}
            </TableCell>
            <TableCell class="text-[13px] text-muted-foreground">
              {{ item.owner }}
            </TableCell>
            <TableCell class="text-right text-[13px] tabular-nums text-foreground">
              {{ item.bidder_count }}
            </TableCell>
            <TableCell>
              <!-- 18 像素的圆环读不出弧长，像加载圈；表格里只用等级标签，颜色与文字两重编码 -->
              <GradeBadge :grade="item.grade" />
            </TableCell>
            <TableCell class="text-right text-[13px] font-medium tabular-nums text-foreground">
              {{ item.clue_count }}
            </TableCell>
            <TableCell class="text-[13px] tabular-nums text-muted-foreground">
              {{ item.last_analysis_at ? formatTime(item.last_analysis_at) : '还没有分析' }}
            </TableCell>
            <TableCell>
              <span :class="['inline-flex items-center gap-1.5 text-[13px]', STATUS_TEXT[item.status]]">
                <span :class="['size-1.5 shrink-0 rounded-full', STATUS_DOT[item.status]]" aria-hidden="true" />
                {{ PROJECT_STATUS[item.status] }}
              </span>
            </TableCell>
            <TableCell class="pr-5 text-right" @click.stop>
              <DropdownMenu v-if="canConfigure">
                <DropdownMenuTrigger as-child>
                  <Button variant="ghost" size="xs" class="text-muted-foreground" :aria-label="`${item.name}的操作`">
                    <MoreHorizontal :size="15" :stroke-width="1.75" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" class="w-44">
                  <DropdownMenuItem class="gap-2" @click="openProject(item)">
                    <ArrowUpRight :size="14" :stroke-width="1.75" />
                    打开项目
                  </DropdownMenuItem>
                  <DropdownMenuItem class="gap-2" @click="askAgent(item)">
                    <MessageCircleQuestion :size="14" :stroke-width="1.75" />
                    问智能体
                  </DropdownMenuItem>
                  <DropdownMenuItem class="gap-2 text-grade-high focus:text-grade-high" @click="pendingDelete = item">
                    <Trash2 :size="14" :stroke-width="1.75" />
                    删除项目
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </Panel>

    <!-- 删除项目：二次确认，要求输入项目名；写明删掉什么、保留什么 -->
    <Dialog :open="Boolean(pendingDelete)" @update:open="(value) => { if (!value) closeDelete() }">
      <DialogContent class="sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle>删除项目</DialogTitle>
          <DialogDescription>这一步不可撤销。请先看清会删掉什么、保留什么。</DialogDescription>
        </DialogHeader>
        <div v-if="pendingDelete" class="flex flex-col gap-3">
          <ul class="flex flex-col gap-2 rounded-md bg-muted/60 px-4 py-3 text-[13px] leading-[1.7] text-foreground">
            <li>· 项目信息、投标人档案、材料记录与原文件（{{ pendingDelete.document_count }} 份）全部删除；</li>
            <li>· 历次分析的线索、关联组、复核记录一并删除；</li>
            <li>· 已导出到本地的报告不受影响；沉淀进知识库的材料不会自动删。</li>
          </ul>
          <div class="grid gap-1.5">
            <Label for="confirm-project-delete" class="text-[13px]">
              请输入项目名称确认：<span class="font-medium text-foreground">{{ pendingDelete.name }}</span>
            </Label>
            <Input id="confirm-project-delete" v-model="confirmName" class="h-10" placeholder="与项目名称完全一致" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="closeDelete">取消</Button>
          <Button
            variant="destructive"
            :disabled="!canDelete || removeProject.isPending.value"
            @click="removeProject.mutate()"
          >
            {{ removeProject.isPending.value ? '正在删除…' : '确认删除' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </AppShell>
</template>
