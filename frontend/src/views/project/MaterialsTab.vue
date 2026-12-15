<script setup lang="ts">
/**
 * 项目“材料”页签：回答材料齐不齐、还缺什么。
 * 四类材料分区、投标人就绪情况、待补数据的提示与上传入口，以及招标文件体检入口。
 * 真实项目（source: 'live'）在这里上传并在线打开原文；内置项目不收上传，给了去新建项目的说明。
 */
import { ArrowRight, CircleAlert, ExternalLink, FileStack, FolderX, Play, TriangleAlert, Users } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import MaterialSectionPanel from '@/components/materials/MaterialSectionPanel.vue'
import MaterialUploadPanel from '@/components/materials/MaterialUploadPanel.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { useMaterials, useProject, useStartAnalysis } from '@/composables/useData'
import { useAuth } from '@/composables/useAuth'
import { errorText } from '@/lib/api'
import { biddersApi } from '@/lib/api/project'
import { isBackendStarting } from '@/lib/api/project'
import type { MaterialBidder, MaterialItem, MaterialRole, MaterialSection, MissingData } from '@/lib/types/analysis'
import type { Bidder } from '@/lib/types/project'

import TenderCheckDrawer from './TenderCheckDrawer.vue'

const props = defineProps<{ projectId: string }>()

const router = useRouter()
const materials = useMaterials(() => props.projectId)
const project = useProject(() => props.projectId)
const start = useStartAnalysis(() => props.projectId)
const viewer = useDocumentViewer()

/** 真实项目才能上传、能点开原文；内置项目没有原件，文件名不做成链接 */
const isLive = computed(() => project.data.value?.source === 'live')
const board = computed(() => materials.data.value)
const missing = computed(() => board.value?.missing ?? [])
const bidders = computed(() => board.value?.bidders ?? [])
/** 改归属的下拉只用到编号与名称 */
const bidderOptions = computed<Bidder[]>(() =>
  bidders.value.map((bidder) => ({
    id: bidder.id,
    project_id: props.projectId,
    name: bidder.name,
    credit_code: null,
    package_no: null,
    note: null,
    created_at: '',
    document_count: bidder.document_count,
  })),
)
const materialStats = computed<StatBandItem[]>(() => {
  const sections = board.value?.sections ?? []
  const all = sections.flatMap((section) => section.items)
  const parsed = all.filter((item) => item.parse_status === 'parsed').length
  const failed = all.filter((item) => item.parse_status === 'failed').length
  return [
    { label: '材料总数', value: all.length, unit: '份', tone: 'primary' },
    { label: '已读取', value: parsed, unit: '份', tone: parsed === all.length && all.length ? 'ok' : 'default' },
    { label: '读取失败', value: failed, unit: '份', tone: failed ? 'high' : 'muted' },
    { label: '投标人', value: bidders.value.length, unit: '家' },
    { label: '投标人就绪', value: readyBidders.value.length, unit: '家', tone: readyBidders.value.length === bidders.value.length && bidders.value.length ? 'ok' : 'default' },
    { label: '待补材料', value: missing.value.length, unit: '项', tone: missing.value.length ? 'suspect' : 'muted' },
  ]
})

const readyBidders = computed(() => bidders.value.filter((bidder) => bidder.ready))
const starting = ref(false)
const checkOpen = ref(false)
const auth = useAuth()
/** 能不能改材料：真实项目 + 有材料上传权限。内置项目没有原件，不提供删除与替换 */
const canEditMaterials = computed(() => Boolean(isLive.value) && auth.has('material.upload'))

/** 四类材料按主次取用：招标文件、投标文件整行，平台导出表与评标资料并排 */
function sectionOf(role: MaterialRole): MaterialSection | null {
  return board.value?.sections.find((section) => section.role === role) ?? null
}
const tenderSection = computed(() => sectionOf('tender'))
const bidSection = computed(() => sectionOf('bid'))
const sideSections = computed(() => [sectionOf('platform'), sectionOf('evaluation')].filter((item): item is MaterialSection => Boolean(item)))

function openFile(item: MaterialItem) {
  viewer.show({
    documentId: item.id,
    title: item.title || item.file_name,
    fileName: item.file_name,
    mime: item.mime ?? null,
  })
}

async function beginAnalysis() {
  if (starting.value) return
  starting.value = true
  try {
    await start.mutateAsync()
    void router.push(`/projects/${props.projectId}/analysis`)
  } catch (error) {
    toast.error('分析启动失败', { description: errorText(error) })
  } finally {
    starting.value = false
  }
}

/* ---------------- 投标人改名与删除 ---------------- */

const queryClient = useQueryClient()
const editingBidder = ref<MaterialBidder | null>(null)
const bidderName = ref('')
const pendingBidderDelete = ref<MaterialBidder | null>(null)

function editBidder(bidder: MaterialBidder) {
  editingBidder.value = bidder
  bidderName.value = bidder.name
}
function closeBidderEdit() {
  editingBidder.value = null
  bidderName.value = ''
}

function refreshBidders() {
  void queryClient.invalidateQueries({ queryKey: ['materials', props.projectId] })
  void queryClient.invalidateQueries({ queryKey: ['project', props.projectId] })
  void queryClient.invalidateQueries({ queryKey: ['projects'] })
}

const renameBidder = useMutation({
  mutationFn: () => biddersApi.update(editingBidder.value!.id, { name: bidderName.value.trim() }),
  onSuccess: () => {
    const name = bidderName.value.trim()
    closeBidderEdit()
    refreshBidders()
    toast.success(`已改名为「${name}」`, { description: '下一次分析与报告会用新名称；已出结论不变。' })
  },
  onError: (error) => toast.error('改名失败', { description: errorText(error) }),
})

const removeBidder = useMutation({
  mutationFn: () => biddersApi.remove(pendingBidderDelete.value!.id),
  onSuccess: () => {
    const name = pendingBidderDelete.value?.name ?? ''
    pendingBidderDelete.value = null
    refreshBidders()
    toast.success(`已删除「${name}」`, { description: '名下投标文件一并删除；已出结论不变。' })
  },
  onError: (error) => toast.error('删除失败', { description: errorText(error) }),
})

/** 缺什么的入口：材料页内的滚到上传区，或去检索平台 */
function goToMissing(item: MissingData) {
  if (item.action.to === `/projects/${props.projectId}/materials`) {
    document.getElementById('upload-materials')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  } else {
    void router.push(item.action.to)
  }
}
</script>

<template>
  <!-- 后端还没起来 -->
  <div v-if="materials.isError.value && isBackendStarting(materials.error.value)" class="panel p-6">
    <div class="flex flex-col items-center justify-center px-2 py-8 text-center">
      <div class="flex size-10 items-center justify-center rounded-full bg-muted text-muted-foreground">
        <FileStack :size="20" :stroke-width="1.75" aria-hidden="true" />
      </div>
      <p class="mt-3.5 text-[15px] font-medium text-foreground">正在启动，材料马上就能看</p>
      <p class="mt-1.5 max-w-[480px] text-sm leading-[1.65] text-muted-foreground">
        慧眼识标正在连接本地服务，首次启动约需一分钟。页面会自动恢复，无需刷新。
      </p>
      <Button class="mt-5" variant="outline" @click="() => materials.refetch()">立即重试</Button>
    </div>
  </div>

  <div v-else-if="materials.isError.value">
    <ErrorNotice :error="materials.error.value" @retry="() => materials.refetch()" />
  </div>

  <!-- 加载骨架 -->
  <div v-else-if="materials.isLoading.value" class="space-y-5">
    <Skeleton class="h-24 w-full" />
    <div class="grid gap-5 lg:grid-cols-2 [&>*]:min-w-0">
      <Skeleton class="h-56 w-full" />
      <Skeleton class="h-56 w-full" />
    </div>
    <Skeleton class="h-44 w-full" />
  </div>

  <div v-else-if="board" class="flex flex-col gap-4">
    <StatBand :items="materialStats" />
    <!-- 还缺什么：一行一条，每条都能点 -->
    <Panel v-if="missing.length" title="还缺什么" description="补上就能多分析几类特征；每条都能点，直接到要补的地方">
      <ul class="divide-y divide-border">
        <li
          v-for="item in missing"
          :key="item.key"
          class="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3 first:pt-0 last:pb-0"
        >
          <div class="flex min-w-0 items-start gap-2.5">
            <TriangleAlert :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-grade-suspect" aria-hidden="true" />
            <div class="min-w-0">
              <p class="text-sm font-medium text-foreground">
                缺{{ item.label }}<span class="mx-1.5 text-border" aria-hidden="true">·</span
                ><span class="font-normal text-muted-foreground">{{ item.unlocks }}</span>
              </p>
              <p class="mt-0.5 text-[13px] leading-[1.6] text-muted-foreground">怎么补：{{ item.how }}</p>
            </div>
          </div>
          <Button variant="outline" size="sm" class="shrink-0" @click="goToMissing(item)">
            {{ item.action.label }}
            <ArrowRight :size="14" :stroke-width="1.75" aria-hidden="true" />
          </Button>
        </li>
      </ul>
    </Panel>

    <!-- 材料够两家以上：醒目的开始分析入口 -->
    <div
      v-if="board.ready && project.data.value?.status !== 'running'"
      class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-panel border border-primary/30 bg-primary-soft px-5 py-4"
    >
      <div class="min-w-0">
        <p class="text-sm font-semibold text-foreground">投标文件已就绪 {{ readyBidders.length }} 家，可以开始分析了</p>
        <p class="mt-0.5 text-[13px] text-muted-foreground">
          分析会比对各家的文档属性、正文、联系方式与报价，聚出关联组并给出风险等级。
        </p>
      </div>
      <Button size="lg" class="shrink-0" :disabled="starting" @click="beginAnalysis">
        <Play :size="16" :stroke-width="1.75" aria-hidden="true" />
        {{ starting ? '正在开始…' : '开始分析' }}
      </Button>
    </div>
    <div
      v-else-if="project.data.value?.status === 'running'"
      class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-panel border border-border bg-secondary px-5 py-4"
    >
      <p class="text-sm text-foreground">分析正在进行，本轮结束前材料保持只读。</p>
      <Button variant="outline" size="sm" @click="router.push(`/projects/${props.projectId}/analysis`)">查看分析进度</Button>
    </div>

    <!-- 四类材料：招标文件、投标文件各占整行，平台导出表与评标资料并排 -->
    <div class="grid items-start gap-5 xl:grid-cols-2 [&>*]:min-w-0">
      <MaterialSectionPanel
        v-if="tenderSection"
        class="xl:col-span-2"
        :section="tenderSection"
        :openable="Boolean(isLive)"
        :project-id="projectId"
        :bidders="bidderOptions"
        :can-edit="canEditMaterials"
        @open="openFile"
        @tender-check="checkOpen = true"
      />
      <MaterialSectionPanel
        v-if="bidSection"
        class="xl:col-span-2"
        :section="bidSection"
        :openable="Boolean(isLive)"
        :project-id="projectId"
        :bidders="bidderOptions"
        :can-edit="canEditMaterials"
        @open="openFile"
      />
      <MaterialSectionPanel
        v-for="section in sideSections"
        :key="section.role"
        :section="section"
        :openable="Boolean(isLive)"
        :project-id="projectId"
        :bidders="bidderOptions"
        :can-edit="canEditMaterials"
        @open="openFile"
      />
    </div>

    <!-- 投标人就绪情况 -->
    <Panel title="投标人就绪情况" :description="`${bidders.length} 家投标人，其中 ${readyBidders.length} 家投标文件已就绪`">
      <div v-if="bidders.length" class="overflow-x-auto">
        <table class="w-full min-w-[560px] text-left text-[13px]">
          <thead>
            <tr class="border-b border-border bg-muted/60 text-xs text-muted-foreground">
              <th scope="col" class="px-5 py-2 font-medium">投标人</th>
              <th scope="col" class="px-3 py-2 text-right font-medium">投标文件</th>
              <th scope="col" class="px-5 py-2 font-medium">就绪情况</th>
              <th v-if="canEditMaterials" scope="col" class="w-24 px-5 py-2 text-right font-medium">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-border">
            <tr
              v-for="bidder in bidders"
              :key="bidder.id"
              :class="bidder.ready ? '' : 'bg-muted/40'"
              class="transition-colors duration-150 hover:bg-muted/60"
            >
              <td class="px-5 py-2.5 font-medium text-foreground">{{ bidder.name }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums text-muted-foreground">{{ bidder.document_count }} 份</td>
              <td class="px-5 py-2.5">
                <span v-if="bidder.ready" class="inline-flex items-center gap-1.5 font-medium text-grade-ok">
                  <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                  已就绪
                </span>
                <span v-else-if="bidder.document_count" class="inline-flex items-center gap-1.5 font-medium text-grade-high">
                  <CircleAlert :size="13" :stroke-width="1.75" aria-hidden="true" />
                  没就绪：文件没有解析成功
                </span>
                <span v-else class="inline-flex items-center gap-1.5 font-medium text-muted-foreground">
                  <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                  没就绪：还没有上传投标文件
                </span>
              </td>
              <td v-if="canEditMaterials" class="px-5 py-2.5 text-right whitespace-nowrap">
                <Button variant="ghost" size="xs" class="text-muted-foreground" @click="editBidder(bidder)">改名</Button>
                <Button variant="ghost" size="xs" class="text-muted-foreground hover:text-grade-high" @click="pendingBidderDelete = bidder">
                  删除
                </Button>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-if="readyBidders.length < bidders.length" class="border-t border-border px-5 py-3 text-xs leading-[1.6] text-muted-foreground">
          没就绪的投标人没法参与比对；把文件补齐或重新解析后，回到这里看就绪情况。
        </p>
      </div>
      <EmptyState
        v-else
        :icon="Users"
        title="还没有投标人"
        :description="
          isLive
            ? '先在下面上传各家投标文件，或把每家一个文件夹整包拖入，自动按文件夹名建档。'
            : '这是内置项目，名单已经给定。要用自己的材料，新建一个项目再上传。'
        "
      />
    </Panel>

    <!-- 上传区 -->
    <Panel
      v-if="isLive"
      title="上传材料"
      description="先选材料类型与投标人，再点选或拖入文件；各家投标文件也可以整文件夹拖入，自动建档"
      class="scroll-mt-20"
    >
      <div id="upload-materials">
        <!-- 投标人改名 -->
    <Dialog :open="Boolean(editingBidder)" @update:open="(value) => { if (!value) closeBidderEdit() }">
      <DialogContent class="sm:max-w-[480px]">
        <DialogHeader>
          <DialogTitle>修改投标人名称</DialogTitle>
          <DialogDescription>改名只影响名单与后续分析里的称谓，已出的结论不变。</DialogDescription>
        </DialogHeader>
        <div v-if="editingBidder" class="grid gap-1.5">
          <Label for="bidder-name" class="text-[13px]">投标人名称</Label>
          <Input id="bidder-name" v-model="bidderName" class="h-10" placeholder="与营业执照上的名称一致" />
        </div>
        <DialogFooter>
          <Button variant="outline" @click="closeBidderEdit">取消</Button>
          <Button :disabled="!bidderName.trim() || renameBidder.isPending.value" @click="renameBidder.mutate()">
            {{ renameBidder.isPending.value ? '正在保存…' : '保存' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 删除投标人 -->
    <Dialog :open="Boolean(pendingBidderDelete)" @update:open="(value) => { if (!value) pendingBidderDelete = null }">
      <DialogContent class="sm:max-w-[480px]">
        <DialogHeader>
          <DialogTitle>删除投标人</DialogTitle>
          <DialogDescription>
            将删除「{{ pendingBidderDelete?.name }}」及其名下的 {{ pendingBidderDelete?.document_count ?? 0 }} 份投标文件，不可撤销。
          </DialogDescription>
        </DialogHeader>
        <p class="rounded-md bg-muted/60 px-3.5 py-3 text-[13px] leading-[1.7] text-muted-foreground">
          已出的分析结论与报告不变；需要按现有名单重算时，在分析页点「重新分析」。
        </p>
        <DialogFooter>
          <Button variant="outline" @click="pendingBidderDelete = null">取消</Button>
          <Button variant="destructive" :disabled="removeBidder.isPending.value" @click="removeBidder.mutate()">
            {{ removeBidder.isPending.value ? '正在删除…' : '删除' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <MaterialUploadPanel :project-id="projectId" :bidders="bidders" />
      </div>
    </Panel>

    <!-- 内置项目：如实说明，不收上传 -->
    <Panel v-else title="上传材料" description="内置项目的材料由数据文件提供" class="scroll-mt-20">
      <div
        id="upload-materials"
        class="flex flex-col items-center rounded-md border border-dashed border-border px-6 py-8 text-center"
      >
        <div class="flex size-10 items-center justify-center rounded-full bg-muted text-muted-foreground">
          <FolderX :size="20" :stroke-width="1.75" aria-hidden="true" />
        </div>
        <p class="mt-3.5 text-[15px] font-medium text-foreground">这是内置项目，不接受上传</p>
        <p class="mt-1.5 max-w-[460px] text-sm leading-[1.65] text-muted-foreground">
          要用自己的材料做分析，新建一个项目，把招标文件和各家投标文件传上去就行。
        </p>
        <Button class="mt-5" @click="router.push('/projects/new')">
          新建项目
          <ExternalLink :size="15" :stroke-width="1.75" aria-hidden="true" />
        </Button>
      </div>
    </Panel>

    <TenderCheckDrawer v-model:open="checkOpen" :project-id="projectId" />
  </div>

  <!-- 兜底空态 -->
  <EmptyState
    v-else
    :icon="FileStack"
    title="还没有材料数据"
    :description="
      isLive
        ? '上传招标文件和各家投标文件后，这里会列出全部材料。'
        : '内置项目的材料由数据文件提供，请重新加载后再试。'
    "
  >
    <Button variant="outline" @click="() => materials.refetch()">重新加载</Button>
  </EmptyState>
</template>
