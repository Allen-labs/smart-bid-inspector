<script setup lang="ts">
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { ArrowLeft, ArrowRight, CheckCircle2, ClipboardCheck, ExternalLink, FileSpreadsheet, FileText, Files, Play, Plus, Table2, Users } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import Panel from '@/components/common/Panel.vue'
import BidderDialog from '@/components/project/BidderDialog.vue'
import UploadZone from '@/components/project/UploadZone.vue'
import FolderDropZone from '@/components/wizard/FolderDropZone.vue'
import StartupNotice from '@/components/wizard/StartupNotice.vue'
import { Alert } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Steps } from '@/components/ui/steps'
import AppShell from '@/layouts/AppShell.vue'
import { errorText } from '@/lib/api'
import { runsApi } from '@/lib/api/inspection'
import { biddersApi, documentsApi, isBackendStarting, projectsApi } from '@/lib/api/project'
import { JURISDICTIONS, PARSE_LABEL, PROCUREMENT_MODES, formatBytes } from '@/lib/format'
import { INDUSTRIES } from '@/lib/grades'
import type { Document, DocumentRole, Jurisdiction, Project } from '@/lib/types'

/** 第一步右侧的准备清单：每类材料用来分析什么 */
const MATERIALS = [
  { icon: FileText, title: '招标文件', text: '资格条件、评分办法、实质性条款。用于排除照录招标文件的段落，也可做招标文件体检。' },
  { icon: Files, title: '各家投标文件', text: '每家一份或多份，至少两家方可互相比对。可整文件夹拖入，以子文件夹名作为投标人名。' },
  { icon: Table2, title: '平台导出表', text: '交易平台导出的开标记录，用于分析制作机器码、加密锁号、上传地址与保证金账户。' },
  { icon: ClipboardCheck, title: '评标资料', text: '评分汇总表与各专家评分表，开标后取得，用于分析评标打分异常。' },
]

const STEPS = [
  { title: '项目信息', description: '名称、采购方式、适用范围' },
  { title: '上传材料', description: '招标文件、各家投标文件、平台导出表' },
  { title: '开始分析', description: '核对材料并发起分析' },
]

const router = useRouter()
const route = useRoute()
const queryClient = useQueryClient()

const step = ref(0)
const form = ref({
  name: '',
  procurement_mode: '',
  jurisdiction: 'gov' as Jurisdiction,
  /** 所属行业：决定知识库按哪个领域检索依据；可以不选，不选时按通用处理 */
  industry: '',
})
const project = ref<Project | null>(null)
const createError = ref<unknown>(null)
const startError = ref('')
const bidderDialogOpen = ref(false)

const projectId = computed(() => project.value?.id ?? '')

// 刷新或从别的页面回到 /projects/new?project=<编号>：把那个项目接着打开，停在上传这一步
onMounted(async () => {
  const wanted = typeof route.query.project === 'string' ? route.query.project : ''
  if (!wanted || project.value) return
  try {
    project.value = await projectsApi.get(wanted)
    step.value = 1
  } catch {
    // 项目不在了（已删除或无权访问）：留在第一步，不弹错
    void router.replace({ path: '/projects/new' })
  }
})
const backendStarting = computed(() => isBackendStarting(createError.value))

const { mutate: createProject, isPending: creating } = useMutation({
  mutationFn: async (target: 'upload' | 'materials') => {
    const created = await projectsApi.create({
      name: form.value.name.trim(),
      procurement_mode: form.value.procurement_mode || null,
      jurisdiction: form.value.jurisdiction,
      industry: form.value.industry || null,
    })
    return { created, target }
  },
  onSuccess: ({ created, target }) => {
    project.value = created
    createError.value = null
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
    if (target === 'materials') {
      toast.success('项目已创建，前往项目材料页。')
      void router.push(`/projects/${created.id}/materials`)
    } else {
      step.value = 1
      // 把项目编号写进地址：刷新或分享这一步的链接都还在同一个项目上。
      // 以前建完仍是 /projects/new，刷新一下就找不到刚建的项目，只能去列表里翻。
      void router.replace({ path: '/projects/new', query: { project: created.id, step: 'upload' } })
      toast.success('项目已创建，现在可以上传材料了。')
    }
  },
  onError: (error) => {
    createError.value = error
  },
})

const documents = useQuery({
  queryKey: computed(() => ['project', projectId.value, 'documents']),
  queryFn: () => documentsApi.list(projectId.value),
  enabled: computed(() => projectId.value !== ''),
  refetchInterval: (query) => {
    const items = query.state.data?.items ?? []
    const parsing = items.some((doc) => doc.parse_status === 'pending' || String(doc.parse_status) === 'parsing')
    return parsing ? 2500 : false
  },
})

const bidders = useQuery({
  queryKey: computed(() => ['project', projectId.value, 'bidders']),
  queryFn: () => biddersApi.list(projectId.value),
  enabled: computed(() => projectId.value !== ''),
})

const docs = computed<Document[]>(() => documents.data.value?.items ?? [])
const bidderList = computed(() => bidders.data.value?.items ?? [])

const byRole = (role: DocumentRole) => docs.value.filter((doc) => doc.role === role)
const tenderDocs = computed(() => byRole('tender'))
const bidDocs = computed(() => byRole('bid'))
const platformDocs = computed(() => byRole('platform'))

function bidderDocs(bidderId: string): Document[] {
  return bidDocs.value.filter((doc) => doc.bidder_id === bidderId)
}

const biddersWithFiles = computed(() => {
  const ids = new Set(bidDocs.value.map((doc) => doc.bidder_id).filter(Boolean))
  return ids.size
})

const parsingCount = computed(
  () => docs.value.filter((doc) => doc.parse_status === 'pending' || String(doc.parse_status) === 'parsing').length,
)

const canStart = computed(() => biddersWithFiles.value >= 2)

const missingHint = computed(() => {
  if (biddersWithFiles.value === 0) {
    return '还没有上传投标文件。围标串标风险分析需要至少 2 家投标人的投标文件用于跨主体比对。'
  }
  if (biddersWithFiles.value === 1) {
    return '当前只有 1 家投标人上传了投标文件，还差至少 1 家，暂时无法进行跨主体比对。'
  }
  return ''
})

function parseStatusClass(status: string): string {
  if (status === 'parsed') return 'text-grade-ok'
  if (status === 'failed') return 'text-grade-high'
  if (status === 'parsing') return 'text-primary'
  return 'text-muted-foreground'
}

const { mutate: startAnalysis, isPending: starting } = useMutation({
  mutationFn: () => runsApi.start(projectId.value, 'mid'),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['project', projectId.value] })
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
    toast.success('已开始分析，正在进入项目分析页。')
    void router.push(`/projects/${projectId.value}/analysis`)
  },
  onError: (error) => {
    startError.value = error instanceof Error ? error.message : errorText(error)
  },
})

function submitStepOne(target: 'upload' | 'materials') {
  if (!form.value.name.trim()) return
  if (project.value) {
    if (target === 'materials') {
      void router.push(`/projects/${project.value.id}/materials`)
    } else {
      step.value = 1
    }
    return
  }
  createProject(target)
}

function goNext() {
  if (step.value === 0) {
    submitStepOne('upload')
    return
  }
  if (step.value === 1) {
    startError.value = ''
    step.value = 2
  }
}
</script>

<template>
  <AppShell>
    <div class="mx-auto max-w-[1040px]">
      <header class="mb-5">
        <h1 class="font-display text-[24px] leading-[1.2] tracking-[-0.015em] text-foreground">新建项目</h1>
        <p class="mt-1 text-[13px] leading-6 text-muted-foreground">一个项目对应一次招标：填写项目信息、上传材料后即可开始分析。</p>
      </header>

      <div class="mb-6 rounded-panel border border-border bg-card px-6 py-4 shadow-card">
        <Steps :steps="STEPS" :current="step" />
      </div>

      <!-- 项目已创建状态条 -->
      <div
        v-if="project"
        role="status"
        class="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-panel border border-grade-ok-border bg-grade-ok-bg px-4 py-3 text-sm text-grade-ok"
      >
        <div class="flex items-center gap-2">
          <CheckCircle2 :size="16" :stroke-width="1.75" class="shrink-0" aria-hidden="true" />
          <span>
            项目已创建：<strong class="font-medium text-foreground">{{ project.name }}</strong>
          </span>
        </div>
        <RouterLink
          :to="`/projects/${project.id}/materials`"
          class="inline-flex items-center gap-1 text-xs font-medium text-primary underline-offset-4 hover:underline"
        >
          进入项目材料页
          <ExternalLink :size="13" :stroke-width="1.75" aria-hidden="true" />
        </RouterLink>
      </div>

      <!-- 第一步：填项目信息；右边告诉用户要准备哪些材料 -->
      <div v-if="step === 0" class="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_400px]">
      <Panel
        title="填写项目信息"
        description="一个项目对应一次招标。点击“下一步”即创建项目，随后进入材料上传。"
      >
        <StartupNotice v-if="backendStarting" :error="createError" :retrying="creating" @retry="submitStepOne('upload')" />

        <form v-else class="space-y-5" novalidate @submit.prevent="goNext">
          <div class="space-y-2">
            <Label for="project-name">
              项目名称 <span class="text-destructive">*</span>
            </Label>
            <Input
              id="project-name"
              v-model="form.name"
              maxlength="200"
              placeholder="例如：2026 年市政道路照明设施养护采购"
              autocomplete="off"
              autofocus
            />
          </div>

          <div class="grid gap-4 sm:grid-cols-3">
            <div class="space-y-2">
              <Label for="project-mode">采购方式</Label>
              <Select v-model="form.procurement_mode">
                <SelectTrigger id="project-mode" class="w-full">
                  <SelectValue placeholder="选填" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="mode in PROCUREMENT_MODES" :key="mode" :value="mode">
                    {{ mode }}
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div class="space-y-2">
              <Label for="project-jurisdiction">适用范围</Label>
              <Select v-model="form.jurisdiction">
                <SelectTrigger id="project-jurisdiction" class="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="(label, value) in JURISDICTIONS" :key="value" :value="value">
                    {{ label }}
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div class="space-y-2">
              <Label for="project-industry">所属行业</Label>
              <Select v-model="form.industry">
                <SelectTrigger id="project-industry" class="w-full">
                  <SelectValue placeholder="选填，按通用处理" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="item in INDUSTRIES" :key="item.key" :value="item.key">
                    {{ item.name }}
                  </SelectItem>
                </SelectContent>
              </Select>
              <p class="text-xs leading-5 text-muted-foreground">决定知识库按哪个领域检索依据。</p>
            </div>
          </div>

          <Alert v-if="createError" tone="error">
            <p class="text-xs leading-[1.6]">项目创建失败：{{ errorText(createError) }}</p>
          </Alert>

          <div class="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
            <Button
              type="button"
              variant="outline"
              :disabled="!form.name.trim() || creating"
              @click="submitStepOne('materials')"
            >
              {{ project ? '进入项目材料页' : '创建并稍后上传' }}
            </Button>
            <Button type="submit" size="lg" :disabled="!form.name.trim() || creating">
              {{ creating ? '创建中…' : project ? '下一步：上传材料' : '创建并下一步' }}
              <ArrowRight :size="16" :stroke-width="1.75" />
            </Button>
          </div>
        </form>
      </Panel>

      <Panel title="要准备的材料" description="材料越齐，能分析的特征越多">
        <ol class="divide-y divide-border">
          <li v-for="item in MATERIALS" :key="item.title" class="flex gap-3 py-3.5 first:pt-0 last:pb-0">
            <span class="flex size-8 shrink-0 items-center justify-center rounded-sm bg-primary-soft text-primary">
              <component :is="item.icon" :size="16" :stroke-width="1.75" aria-hidden="true" />
            </span>
            <div class="min-w-0">
              <p class="text-sm font-medium text-foreground">{{ item.title }}</p>
              <p class="mt-0.5 text-[13px] leading-[1.6] text-muted-foreground">{{ item.text }}</p>
            </div>
          </li>
        </ol>
      </Panel>
      </div>

      <!-- 第二步：上传材料 -->
      <div v-else-if="step === 1 && project" class="space-y-5">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="text-sm text-muted-foreground tabular-nums">
            已上传招标文件 <strong class="text-foreground">{{ tenderDocs.length }}</strong> 份 ·
            已建档投标人 <strong class="text-foreground">{{ bidderList.length }}</strong> 家（<strong class="text-foreground">{{ biddersWithFiles }}</strong> 家已传文件）·
            平台导出表 <strong class="text-foreground">{{ platformDocs.length }}</strong> 份
            <span v-if="parsingCount > 0" class="ml-2 text-primary">· {{ parsingCount }} 份正在解析</span>
          </div>
          <div class="flex items-center gap-2">
            <Button variant="outline" @click="step = 0">
              <ArrowLeft :size="16" :stroke-width="1.75" />
              上一步
            </Button>
            <Button size="lg" @click="goNext">
              下一步
              <ArrowRight :size="16" :stroke-width="1.75" />
            </Button>
          </div>
        </div>

        <!-- 招标文件 -->
        <Panel title="招标文件" description="采购文件、答疑澄清、最高限价依据等" heading-id="upload-tender">
          <template #actions>
            <span class="inline-flex items-center gap-1.5 text-xs tabular-nums text-muted-foreground">
              <FileText :size="14" :stroke-width="1.75" aria-hidden="true" />
              {{ tenderDocs.length }} 份
            </span>
          </template>
          <UploadZone
            :project-id="project.id"
            role="tender"
            label="拖入招标文件，或点击选择文件"
            :compact="tenderDocs.length > 0"
          />
          <ul v-if="tenderDocs.length" class="mt-3 divide-y divide-border rounded-sm border border-border">
            <li
              v-for="doc in tenderDocs"
              :key="doc.id"
              class="flex items-center justify-between gap-3 px-3 py-2 text-[13px]"
            >
              <span class="min-w-0 flex-1 truncate text-foreground" :title="doc.file_name">{{ doc.file_name }}</span>
              <span class="shrink-0 text-xs tabular-nums text-muted-foreground">{{ formatBytes(doc.size) }}</span>
              <span :class="['shrink-0 text-xs', parseStatusClass(doc.parse_status)]">
                {{ PARSE_LABEL[doc.parse_status] ?? doc.parse_status }}
              </span>
            </li>
          </ul>
        </Panel>

        <!-- 各家投标文件 -->
        <Panel
          title="各家投标文件"
          description="支持把包含各家子文件夹的根目录整体拖入，自动按子文件夹名建档；也可以手动新增投标人逐家上传。"
          heading-id="upload-bids"
        >
          <template #actions>
            <Button variant="outline" size="sm" @click="bidderDialogOpen = true">
              <Plus :size="14" :stroke-width="1.75" />
              新增投标人
            </Button>
          </template>

          <FolderDropZone :project-id="project.id" />

          <div v-if="bidderList.length" class="mt-5 space-y-3">
            <p class="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <Users :size="14" :stroke-width="1.75" aria-hidden="true" />
              已建档投标人（{{ bidderList.length }} 家）
            </p>
            <div class="grid gap-3 md:grid-cols-2">
              <div
                v-for="bidder in bidderList"
                :key="bidder.id"
                class="rounded-sm border border-border bg-background/40 p-3.5"
              >
                <div class="mb-2 flex items-center justify-between gap-2">
                  <span class="truncate text-sm font-medium text-foreground" :title="bidder.name">
                    {{ bidder.name }}
                  </span>
                  <span class="shrink-0 text-xs tabular-nums text-muted-foreground">
                    {{ bidderDocs(bidder.id).length }} 份文件
                  </span>
                </div>

                <ul v-if="bidderDocs(bidder.id).length" class="mb-2.5 space-y-1.5">
                  <li
                    v-for="doc in bidderDocs(bidder.id)"
                    :key="doc.id"
                    class="flex items-center justify-between gap-2 rounded-sm bg-card px-2.5 py-1.5 text-xs"
                  >
                    <span class="min-w-0 flex-1 truncate text-foreground" :title="doc.file_name">{{ doc.file_name }}</span>
                    <span :class="['shrink-0', parseStatusClass(doc.parse_status)]">
                      {{ PARSE_LABEL[doc.parse_status] ?? doc.parse_status }}
                    </span>
                  </li>
                </ul>

                <UploadZone
                  :project-id="project.id"
                  role="bid"
                  :bidder-id="bidder.id"
                  :label="bidderDocs(bidder.id).length ? '补充上传投标文件' : '上传该家投标文件'"
                  compact
                />
              </div>
            </div>
          </div>
        </Panel>

        <!-- 平台导出表 -->
        <Panel title="平台导出表" description="选填。交易平台导出的开标记录、保证金缴纳记录、上传机器码与地址等。" heading-id="upload-platform">
          <template #actions>
            <span class="inline-flex items-center gap-1.5 text-xs tabular-nums text-muted-foreground">
              <FileSpreadsheet :size="14" :stroke-width="1.75" aria-hidden="true" />
              {{ platformDocs.length }} 份
            </span>
          </template>
          <UploadZone
            :project-id="project.id"
            role="platform"
            label="拖入平台导出表（Excel / CSV），或点击选择文件"
            :compact="platformDocs.length > 0"
          />
          <ul v-if="platformDocs.length" class="mt-3 divide-y divide-border rounded-sm border border-border">
            <li
              v-for="doc in platformDocs"
              :key="doc.id"
              class="flex items-center justify-between gap-3 px-3 py-2 text-[13px]"
            >
              <span class="min-w-0 flex-1 truncate text-foreground" :title="doc.file_name">{{ doc.file_name }}</span>
              <span class="shrink-0 text-xs tabular-nums text-muted-foreground">{{ formatBytes(doc.size) }}</span>
              <span :class="['shrink-0 text-xs', parseStatusClass(doc.parse_status)]">
                {{ PARSE_LABEL[doc.parse_status] ?? doc.parse_status }}
              </span>
            </li>
          </ul>
        </Panel>

        <div class="flex flex-wrap items-center justify-end gap-2 pt-1">
          <Button variant="outline" @click="step = 0">
            <ArrowLeft :size="16" :stroke-width="1.75" />
            上一步
          </Button>
          <Button size="lg" @click="goNext">
            下一步
            <ArrowRight :size="16" :stroke-width="1.75" />
          </Button>
        </div>

        <BidderDialog v-model:open="bidderDialogOpen" :project-id="project.id" />
      </div>

      <!-- 第三步：开始分析 -->
      <Panel
        v-else-if="step === 2 && project"
        title="核对材料并开始分析"
        description="确认已上传的材料数量，满足条件后即可发起围标串标风险分析。"
        heading-id="step-start"
      >
        <dl class="grid grid-cols-2 gap-4 rounded-sm border border-border bg-muted/40 p-4 sm:grid-cols-4">
          <div>
            <dt class="text-xs text-muted-foreground">招标文件</dt>
            <dd class="mt-1 text-lg font-semibold tabular-nums text-foreground">{{ tenderDocs.length }} 份</dd>
          </div>
          <div>
            <dt class="text-xs text-muted-foreground">已传文件投标人</dt>
            <dd class="mt-1 text-lg font-semibold tabular-nums text-foreground">{{ biddersWithFiles }} 家</dd>
          </div>
          <div>
            <dt class="text-xs text-muted-foreground">投标文件总数</dt>
            <dd class="mt-1 text-lg font-semibold tabular-nums text-foreground">{{ bidDocs.length }} 份</dd>
          </div>
          <div>
            <dt class="text-xs text-muted-foreground">平台导出表</dt>
            <dd class="mt-1 text-lg font-semibold tabular-nums text-foreground">{{ platformDocs.length }} 份</dd>
          </div>
        </dl>

        <Alert v-if="!canStart" tone="warning" class="mt-5">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <p class="text-xs leading-[1.6]">{{ missingHint }}</p>
            <Button variant="outline" size="sm" @click="step = 1">
              <ArrowLeft :size="14" :stroke-width="1.75" />
              回到上传材料
            </Button>
          </div>
        </Alert>

        <Alert v-else tone="info" class="mt-5">
          <p class="text-xs leading-[1.6]">
            已就绪 {{ biddersWithFiles }} 家投标人的投标文件。点击“开始分析”后将自动比对文档属性、正文相似度、联系方式与报价特征，并进入项目分析页查看进度。
          </p>
        </Alert>

        <Alert v-if="startError" tone="error" class="mt-4">
          <p class="text-xs leading-[1.6]">发起分析失败：{{ startError }}</p>
        </Alert>

        <div class="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
          <Button variant="outline" @click="step = 1">
            <ArrowLeft :size="16" :stroke-width="1.75" />
            上一步
          </Button>
          <div class="flex flex-wrap items-center gap-2">
            <Button variant="ghost" as-child>
              <RouterLink :to="`/projects/${project.id}/materials`">稍后分析，查看材料</RouterLink>
            </Button>
            <Button size="lg" :disabled="!canStart || starting" @click="startAnalysis()">
              <Play :size="16" :stroke-width="1.75" />
              {{ starting ? '发起中…' : '开始分析' }}
            </Button>
          </div>
        </div>
      </Panel>
    </div>
  </AppShell>
</template>
