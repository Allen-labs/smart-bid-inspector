<script setup lang="ts">
/**
 * 项目工作台外壳。页签三个，与主线三步一一对应：材料 → 分析 → 报告。
 * 外壳只管项目信息条、页签与页签内容的装载；材料页是本组的，分析与报告由各自的页签组件实现。
 */
import { Archive, FileText, FolderX, LoaderCircle, MessageCircleQuestion, Play, RefreshCw, Settings2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import DocumentViewerHost from '@/components/project/DocumentViewerHost.vue'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import AppShell from '@/layouts/AppShell.vue'
import { isNotFound } from '@/lib/api'
import { openAssistant } from '@/lib/assistantBridge'
import { industryName, PROJECT_STATUS } from '@/lib/grades'
import { PROJECT_TABS, type ProjectTab } from '@/nav'
import { useProgress, useProject, useStartAnalysis } from '@/composables/useData'

import AnalysisTab from './AnalysisTab.vue'
import MaterialsTab from './MaterialsTab.vue'
import ReportTab from './ReportTab.vue'
import SettingsTab from './SettingsTab.vue'

const route = useRoute()
const router = useRouter()

const projectId = computed(() => String(route.params.id ?? ''))
const isTab = (value: unknown): value is ProjectTab =>
  typeof value === 'string' && PROJECT_TABS.some((item) => item.key === value)
const tab = computed<ProjectTab>(() => (isTab(route.params.tab) ? route.params.tab : 'analysis'))

function goTab(key: ProjectTab) {
  if (key === tab.value) return
  void router.push(`/projects/${projectId.value}/${key}`)
}

const project = useProject(projectId)
const progress = useProgress(projectId)
const running = computed(() => Boolean(progress.data.value))

const start = useStartAnalysis(projectId)
const starting = ref(false)
/** 项目设置的抽屉：从页头右上角打开；旧地址 ?settings=1 也直接打开 */
const settingsOpen = ref(route.query.settings === '1')
async function startAnalysis() {
  if (running.value || starting.value || project.data.value?.archived_at) return
  starting.value = true
  try {
    await start.mutateAsync()
    toast.success('分析已开始', { description: '在“分析”页签可以看到进行到哪一步' })
    void router.push(`/projects/${projectId.value}/analysis`)
  } catch (error) {
    toast.error('分析启动失败', { description: error instanceof Error ? error.message : '请稍后重试' })
  } finally {
    starting.value = false
  }
}

const everAnalyzed = computed(() => Boolean(project.data.value?.last_analysis_at))

/** 问智能体：带上这个项目的上下文，在右下角小智能体面板打开，当前页不动 */
function askAgent() {
  if (running.value) return
  openAssistant({ projectId: projectId.value })
}

watch(
  running,
  (value, before) => {
    if (before && !value) void project.refetch()
  },
  { immediate: false },
)
</script>

<template>
  <AppShell>
    <!-- 项目不存在或读取失败 -->
    <EmptyState
      v-if="project.isError.value && isNotFound(project.error.value)"
      :icon="FolderX"
      title="没有这个项目"
      description="项目可能已被删除，或编号有误。请返回项目列表查看现有项目。"
    >
      <Button @click="router.push('/projects')">回项目列表</Button>
    </EmptyState>
    <div v-else-if="project.isError.value">
      <ErrorNotice :error="project.error.value" @retry="() => project.refetch()" />
    </div>

    <!-- 加载骨架 -->
    <div v-else-if="project.isLoading.value" class="space-y-5">
      <div class="panel px-6 py-5">
        <Skeleton class="h-7 w-[420px] max-w-full" />
        <div class="mt-3 flex gap-2">
          <Skeleton class="h-5 w-24" />
          <Skeleton class="h-5 w-28" />
          <Skeleton class="h-5 w-20" />
          <Skeleton class="h-5 w-20" />
        </div>
      </div>
      <Skeleton class="h-10 w-72" />
      <Skeleton class="h-64 w-full" />
    </div>

    <template v-else-if="project.data.value">
      <!-- 项目信息条（报告页是独立文书版面，不再重复项目抬头与页签） -->
      <header v-if="tab !== 'report'" class="panel flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-3.5">
        <div class="min-w-0">
          <h1 class="text-[20px] leading-[1.3] font-semibold tracking-tight text-foreground">{{ project.data.value.name }}</h1>
          <div class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
            <span>{{ industryName(project.data.value.industry, project.data.value.industry_name) }}</span>
            <span aria-hidden="true" class="text-border">·</span>
            <span>{{ project.data.value.procurement_mode }}</span>
            <span aria-hidden="true" class="text-border">·</span>
            <span>{{ project.data.value.group }}</span>
            <span aria-hidden="true" class="text-border">·</span>
            <span>经办人 {{ project.data.value.owner }}</span>
          </div>
          <div class="mt-2 flex flex-wrap items-center gap-2">
            <span
              class="inline-flex items-center gap-1.5 rounded-full border border-border bg-secondary px-2 py-0.5 text-xs font-medium text-foreground"
            >
              <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
              {{ PROJECT_STATUS[project.data.value.status] }}
            </span>
            <GradeBadge :grade="project.data.value.grade" />
            <span
              v-if="project.data.value.archived_at"
              class="inline-flex items-center gap-1.5 rounded-full border border-grade-pending-border bg-grade-pending-bg px-2 py-0.5 text-xs font-medium text-grade-pending"
            >
              <Archive :size="11" :stroke-width="1.75" aria-hidden="true" />
              已归档 · 只读
            </span>
          </div>
        </div>
        <div class="flex shrink-0 flex-col items-end gap-2">
          <div class="flex items-center gap-2">
            <Button v-if="running" size="sm" disabled aria-live="polite">
              <LoaderCircle :size="15" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
              分析中{{ progress.data.value ? ` · ${progress.data.value.step_name}` : '' }}
            </Button>
            <template v-else>
              <Button v-if="everAnalyzed && tab === 'analysis'" size="sm" :disabled="starting || Boolean(project.data.value.archived_at)" @click="startAnalysis">
                <RefreshCw :size="15" :stroke-width="1.75" aria-hidden="true" />
                {{ starting ? '正在开始…' : '重新分析' }}
              </Button>
              <Button v-else-if="!everAnalyzed && tab === 'analysis' && route.query.stage !== 'pre'" size="sm" :disabled="starting || Boolean(project.data.value.archived_at)" @click="startAnalysis">
                <Play :size="15" :stroke-width="1.75" aria-hidden="true" />
                {{ starting ? '正在开始…' : '开始分析' }}
              </Button>
              <Button v-if="everAnalyzed" variant="outline" size="sm" as-child>
                <RouterLink :to="`/projects/${projectId}/report`">
                  <FileText :size="15" :stroke-width="1.75" aria-hidden="true" />
                  查看标中报告
                </RouterLink>
              </Button>
            </template>
          </div>
          <div class="flex items-center gap-1">
            <Button variant="ghost" size="sm" @click="askAgent">
              <MessageCircleQuestion :size="14" :stroke-width="1.75" aria-hidden="true" />
              问智能体
            </Button>
            <Button variant="ghost" size="sm" @click="settingsOpen = true">
              <Settings2 :size="14" :stroke-width="1.75" aria-hidden="true" />
              编辑与设置
            </Button>
          </div>
        </div>
      </header>

      <!-- 页签：路径切换，分享出去能回到同一处 -->
      <nav v-if="tab !== 'report'" class="mt-3 flex items-center gap-1 overflow-x-auto border-b border-border" aria-label="项目页签">
        <button
          v-for="item in PROJECT_TABS"
          :key="item.key"
          type="button"
          :aria-current="tab === item.key ? 'page' : undefined"
          :class="
            tab === item.key
              ? 'border-primary text-foreground'
              : 'border-transparent text-muted-foreground hover:border-border hover:text-foreground'
          "
          class="-mb-px border-b-2 px-3.5 py-2.5 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          @click="goTab(item.key)"
        >
          {{ item.label }}
        </button>
      </nav>

      <div :class="tab === 'report' ? '' : 'mt-4'">
        <MaterialsTab v-if="tab === 'materials'" :project-id="projectId" />
        <AnalysisTab v-else-if="tab === 'analysis'" :project-id="projectId" />
        <ReportTab v-else :project-id="projectId" />
      </div>
    </template>

    <!-- 项目设置：抽屉里改，改完即生效，不占页签 -->
    <Dialog v-model:open="settingsOpen">
      <DialogContent class="max-h-[90vh] gap-0 overflow-hidden p-0 sm:max-w-[1080px]">
        <DialogHeader class="border-b border-border px-5 py-4 pr-12">
          <DialogTitle>项目设置</DialogTitle>
          <DialogDescription>项目信息、分析开关，以及归档与删除；分析开关自下一次分析起生效。</DialogDescription>
        </DialogHeader>
        <div class="max-h-[calc(90vh-84px)] overflow-y-auto px-5 py-4">
          <SettingsTab :project-id="projectId" @deleted="settingsOpen = false" />
        </div>
      </DialogContent>
    </Dialog>

    <DocumentViewerHost />
  </AppShell>
</template>
