<script setup lang="ts">
/**
 * 项目“材料”页签：回答材料齐不齐、还缺什么。
 * 四类材料分区、投标人就绪情况、待补数据的提示与上传入口，以及招标文件体检入口。
 * 真实项目（source: 'live'）在这里上传并在线打开原文；内置项目不收上传，给了去新建项目的说明。
 */
import { ArrowRight, CircleAlert, ExternalLink, FileStack, FileWarning, FolderX, Play, ScanSearch, TriangleAlert, Users } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import MaterialFileTable from '@/components/materials/MaterialFileTable.vue'
import MaterialUploadPanel from '@/components/materials/MaterialUploadPanel.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'
import { useMaterials, useProject, useStartAnalysis } from '@/composables/useData'
import { errorText } from '@/lib/api'
import { isBackendStarting } from '@/lib/api/project'
import type { MaterialItem, MissingData } from '@/lib/types/analysis'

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
const readyBidders = computed(() => bidders.value.filter((bidder) => bidder.ready))
const starting = ref(false)
const checkOpen = ref(false)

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
    toast.error('分析没有开始', { description: errorText(error) })
  } finally {
    starting.value = false
  }
}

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
        慧眼识标正在连接本地服务，首次启动大约需要一分钟。不用刷新页面，这里会自动接上。
      </p>
      <Button class="mt-5" variant="outline" @click="() => materials.refetch()">再试一次</Button>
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

  <div v-else-if="board" class="space-y-5">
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
      <p class="text-sm text-foreground">分析正在进行中，材料这边先不用动。</p>
      <Button variant="outline" size="sm" @click="router.push(`/projects/${props.projectId}/analysis`)">看分析进度</Button>
    </div>

    <!-- 四类材料分区 -->
    <div class="grid items-start gap-5 xl:grid-cols-2 [&>*]:min-w-0">
      <Panel
        v-for="section in board.sections"
        :key="section.role"
        :title="section.label"
        :description="section.purpose"
        :flush="true"
      >
        <template #actions>
          <div class="flex flex-wrap items-center gap-2">
            <span class="rounded-full border border-border bg-secondary px-2 py-0.5 text-xs tabular-nums text-muted-foreground">
              {{ section.items.length }} 份
            </span>
            <span
              v-if="section.items.some((item) => item.parse_status === 'failed')"
              class="inline-flex items-center gap-1 rounded-full border border-grade-high-border bg-grade-high-bg px-2 py-0.5 text-xs font-medium text-grade-high"
            >
              <FileWarning :size="12" :stroke-width="1.75" aria-hidden="true" />
              {{ section.items.filter((item) => item.parse_status === 'failed').length }} 份解析失败
            </span>
            <span
              v-else-if="section.items.some((item) => item.parse_status === 'pending')"
              class="inline-flex items-center gap-1 rounded-full border border-border bg-secondary px-2 py-0.5 text-xs text-muted-foreground"
            >
              {{ section.items.filter((item) => item.parse_status === 'pending').length }} 份待解析
            </span>
            <Button v-if="section.role === 'tender'" variant="outline" size="xs" data-tender-check @click="checkOpen = true">
              <ScanSearch :size="13" :stroke-width="1.75" aria-hidden="true" />
              招标文件体检
            </Button>
          </div>
        </template>
        <MaterialFileTable :items="section.items" :openable="Boolean(isLive)" :show-bidder="section.role === 'bid'" @open="openFile" />
      </Panel>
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
        : '内置项目的材料由数据文件提供，重新加载一下再试。'
    "
  >
    <Button variant="outline" @click="() => materials.refetch()">重新加载</Button>
  </EmptyState>
</template>
