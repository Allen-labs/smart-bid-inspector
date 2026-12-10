<script setup lang="ts">
/**
 * 各家投标文件的上传入口。三种操作都能用：
 *   1. 把「每家一个子文件夹」的根目录整包拖入 → 按子文件夹名建档并上传（最省事）；
 *   2. 直接把各家的投标文件拖进来 → 从文件名里认投标人（如“投标文件-上海某公司.docx”），确认后一键建档上传；
 *   3. 点“选择文件”逐个挑 → 同上。
 * 任何一种情况都不会静默、不会丢文件：能自动认的预填好，认不出的让人在下拉里指定。
 */
import { useQueryClient } from '@tanstack/vue-query'
import { CloudUpload, FileText, FolderPlus, LoaderCircle, Users } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'

import UploadQueueList from '@/components/wizard/UploadQueueList.vue'
import { Alert } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useUploadQueue } from '@/composables/useUploadQueue'
import { errorText } from '@/lib/api'
import { biddersApi } from '@/lib/api/project'
import { isAccepted } from '@/lib/format'
import type { FolderGroup, FolderScan } from '@/lib/types'
import type { Bidder } from '@/lib/types/project'
import { cn } from '@/lib/utils'

const props = defineProps<{ projectId: string }>()

const queryClient = useQueryClient()
const { tasks, upload, retry, cancel, dismiss, clearFinished } = useUploadQueue(() => props.projectId)

const folderInput = ref<HTMLInputElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const dragging = ref(false)
const scanning = ref(false)
const archiving = ref(false)
const failure = ref('')
const scan = ref<FolderScan | null>(null)
const created = ref(0)
const existing = ref(0)
const bidders = ref<Bidder[]>([])

const groups = computed(() => scan.value?.groups ?? [])
const totalFiles = computed(() => groups.value.reduce((sum, group) => sum + group.files.length, 0))

/* ---------------- 散落文件：按文件名认投标人，认不出就让人选 ---------------- */

interface PendingRow {
  file: File
  /** 归到哪一家：id:<编号> / new:<新名称> / none */
  target: string
}

const pending = ref<PendingRow[]>([])

/** 从文件名里认投标人：投标文件-某公司.docx、某公司-投标文件.docx、投标文件（某公司）.docx 都认 */
function inferBidder(fileName: string): string {
  const base = fileName.replace(/\.[^.]+$/, '').trim()
  const patterns = [
    /^投标文件\s*[-_—－:：]\s*(.+)$/,
    /^(.+?)\s*[-_—－]\s*投标文件$/,
    /^投标文件\s*[（(](.+)[)）]$/,
    /^(.+?)\s*[（(]投标文件[)）]$/,
  ]
  for (const pattern of patterns) {
    const hit = base.match(pattern)
    const name = hit?.[1]?.trim()
    // 太短的当认不出（避免“1”“a”这类噪声被当成公司名）
    if (name && name.length >= 2) return name
  }
  return ''
}

const bidderByName = computed(() => new Map(bidders.value.map((bidder) => [bidder.name.trim(), bidder])))

/** 认出的名字已经是项目里的投标人，就用那一家；否则预填“新建” */
function targetOf(fileName: string): string {
  const name = inferBidder(fileName)
  if (!name) return 'none'
  const hit = bidderByName.value.get(name)
  return hit ? `id:${hit.id}` : `new:${name}`
}

function buildPending(files: File[]) {
  pending.value = files.map((file) => ({ file, target: targetOf(file.name) }))
  if (pending.value.length) {
    // 有认不出的就提示一句，不挡住已经认出来的那些
    const unknown = pending.value.filter((row) => row.target === 'none').length
    if (unknown) failure.value = `有 ${unknown} 份文件从名称里认不出投标人，请在下拉里指定归到哪一家。`
  }
}

/** 下拉选项：项目里已有的、以及按文件名新建的 */
function optionsOf(row: PendingRow): Array<{ value: string; label: string }> {
  const out = bidders.value.map((bidder) => ({ value: `id:${bidder.id}`, label: `归到：${bidder.name}` }))
  const inferred = inferBidder(row.file.name)
  if (inferred && !bidderByName.value.has(inferred)) out.push({ value: `new:${inferred}`, label: `新建：${inferred}` })
  return out
}

const pendingReady = computed(
  () => pending.value.length > 0 && pending.value.every((row) => row.target !== 'none' && row.target !== ''),
)

async function uploadPending() {
  if (!pendingReady.value) return
  archiving.value = true
  failure.value = ''
  try {
    const names = [...new Set(pending.value.map((row) => row.target).filter((value) => value.startsWith('new:')).map((value) => value.slice(4)))]
    if (names.length) {
      const result = await biddersApi.createManyOrSequential(props.projectId, names)
      created.value = result.created.length
      existing.value = result.existing.length
    }
    const all = (await biddersApi.list(props.projectId)).items ?? []
    bidders.value = all
    const byName = new Map(all.map((bidder) => [bidder.name.trim(), bidder]))
    const missing: string[] = []
    for (const row of pending.value) {
      const bidder = row.target.startsWith('id:')
        ? all.find((item) => item.id === row.target.slice(3))
        : byName.get(row.target.slice(4))
      if (!bidder) {
        missing.push(row.file.name)
        continue
      }
      const bidderId = bidder.id
      const bidderName = bidder.name
      upload([row.file], 'bid', bidderId, bidderName)
    }
    if (missing.length) failure.value = `以下文件没有找到对应的投标人，未上传：${missing.join('、')}`
    pending.value = []
    refreshProject()
  } catch (error) {
    failure.value = `建档或上传失败：${errorText(error)}`
  } finally {
    archiving.value = false
  }
}

/* ---------------- 文件夹拖入：按子文件夹名建档 ---------------- */

onMounted(async () => {
  // 选文件夹的能力靠这个属性：写进模板会报类型错，挂载时补上
  folderInput.value?.setAttribute('webkitdirectory', '')
  folderInput.value?.setAttribute('directory', '')
  await loadBidders()
})

async function loadBidders() {
  try {
    bidders.value = (await biddersApi.list(props.projectId)).items ?? []
  } catch {
    // 名单读不到时不影响上传：下拉里只剩“新建”选项，上传后会重新拉一次
  }
}

/** 目录读取器一次最多给 100 条，读到空为止。 */
async function entriesOf(entry: FileSystemEntry): Promise<FileSystemEntry[]> {
  const reader = (entry as FileSystemDirectoryEntry).createReader()
  const all: FileSystemEntry[] = []
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject))
    if (!batch.length) break
    all.push(...batch)
  }
  return all
}

async function filesOf(entry: FileSystemEntry): Promise<File[]> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject))
    return [file]
  }
  if (!entry.isDirectory) return []
  const out: File[] = []
  for (const child of await entriesOf(entry)) out.push(...(await filesOf(child)))
  return out
}

/**
 * 拖进来的内容：顶层文件夹里如果还有子文件夹，每个子文件夹是一家投标人；
 * 顶层文件夹里只有文件时，这个文件夹本身就是一家投标人。
 */
async function scanEntries(entries: FileSystemEntry[]): Promise<FolderScan> {
  const groups: FolderGroup[] = []
  const loose: File[] = []
  for (const entry of entries) {
    if (!entry.isDirectory) {
      loose.push(...(await filesOf(entry)))
      continue
    }
    const children = await entriesOf(entry)
    const folders = children.filter((child) => child.isDirectory)
    if (!folders.length) {
      groups.push({ name: entry.name, files: await filesOf(entry) })
      continue
    }
    for (const folder of folders) groups.push({ name: folder.name, files: await filesOf(folder) })
    for (const child of children.filter((item) => !item.isDirectory)) loose.push(...(await filesOf(child)))
  }
  return { groups, loose }
}

/** 用“选择文件夹”挑的文件：靠相对路径还原目录结构，规则与拖入一致。 */
function scanRelativePaths(files: File[]): FolderScan {
  const parsed = files.map((file) => ({
    file,
    dirs: (file.webkitRelativePath || '').split('/').slice(0, -1).filter(Boolean),
  }))
  const depth = Math.max(0, ...parsed.map((item) => item.dirs.length))
  const map = new Map<string, File[]>()
  const loose: File[] = []
  for (const item of parsed) {
    // 只有一个根目录、文件直接在里面：整个文件夹算一家；否则根目录下的第一个子文件夹是一家
    const name = depth <= 1 ? item.dirs[0] : item.dirs[1]
    if (!name) {
      loose.push(item.file)
      continue
    }
    const bucket = map.get(name)
    if (bucket) bucket.push(item.file)
    else map.set(name, [item.file])
  }
  return { groups: [...map.entries()].map(([name, files]) => ({ name, files })), loose }
}

async function handle(files: File[], entries: FileSystemEntry[] | null) {
  failure.value = ''
  created.value = 0
  existing.value = 0
  pending.value = []
  scanning.value = true
  try {
    scan.value = entries && entries.length ? await scanEntries(entries) : scanRelativePaths(files)
  } catch (error) {
    failure.value = `没有读出文件夹结构：${errorText(error)}。可以直接选择文件，或先新增投标人再逐家上传。`
    scan.value = null
  } finally {
    scanning.value = false
  }
  if (!scan.value) return
  if (scan.value.groups.length) await archiveAndUpload()
  // 不在任何文件夹里的文件：不要丢，列出来让人确认归到哪一家
  if (scan.value.loose.length) buildPending(scan.value.loose)
  else if (!scan.value.groups.length) {
    failure.value = '没有读到可上传的文件。支持 docx、pdf、xlsx、csv、txt、md、html、json，单个文件不超过 100 MB。'
  }
}

async function archiveAndUpload() {
  const found = groups.value
  if (!found.length) return
  archiving.value = true
  failure.value = ''
  try {
    const result = await biddersApi.createManyOrSequential(
      props.projectId,
      found.map((group) => group.name),
    )
    const all = (await biddersApi.list(props.projectId)).items ?? []
    bidders.value = all
    const byName = new Map(all.map((bidder) => [bidder.name.trim(), bidder]))
    created.value = result.created.length
    existing.value = result.existing.length
    const missing: string[] = []
    for (const group of found) {
      const bidder = byName.get(group.name.trim())
      if (!bidder) {
        missing.push(group.name)
        continue
      }
      upload(group.files, 'bid', bidder.id, bidder.name)
    }
    if (missing.length) failure.value = `以下投标人建档失败：${missing.join('、')}。可手动新增投标人后再上传。`
    refreshProject()
  } catch (error) {
    failure.value = `投标人建档失败：${errorText(error)}`
  } finally {
    archiving.value = false
  }
}

function refreshProject() {
  void queryClient.invalidateQueries({ queryKey: ['project', props.projectId] })
  void queryClient.invalidateQueries({ queryKey: ['projects'] })
  void queryClient.invalidateQueries({ queryKey: ['materials', props.projectId] })
}

function onDrop(event: DragEvent) {
  dragging.value = false
  const transfer = event.dataTransfer
  if (!transfer) return
  // 条目必须在事件处理里同步取走：处理函数一返回，浏览器就把它们清空了
  const items = Array.from(transfer.items ?? [])
  const entries = items.map((item) => item.webkitGetAsEntry?.() ?? null).filter((entry): entry is FileSystemEntry => entry !== null)
  const files = Array.from(transfer.files ?? [])
  if (!files.length) {
    failure.value = '没有读到拖入的文件。可以改用“选择文件夹”或“选择文件”。'
    return
  }
  void handle(files, entries)
}

function onFolderChange(event: Event) {
  const element = event.target as HTMLInputElement
  const files = Array.from(element.files ?? [])
  element.value = ''
  if (files.length) void handle(files, null)
}

function onFileChange(event: Event) {
  const element = event.target as HTMLInputElement
  const files = Array.from(element.files ?? [])
  element.value = ''
  if (!files.length) return
  const usable = files.filter((file) => isAccepted(file.name))
  if (!usable.length) {
    failure.value = `这些文件格式不支持：${files.map((file) => file.name).join('、')}。支持 docx、pdf、xlsx、csv、txt、md、html、json。`
    return
  }
  failure.value = ''
  scan.value = null
  buildPending(usable)
}
</script>

<template>
  <div>
    <input ref="folderInput" type="file" multiple class="sr-only" aria-label="选择文件夹" @change="onFolderChange" />
    <input ref="fileInput" type="file" multiple class="sr-only" aria-label="选择文件" @change="onFileChange" />

    <div
      role="button"
      tabindex="0"
      aria-label="把各家投标文件拖到这里，或点击选择文件夹"
      :class="
        cn(
          'flex cursor-pointer flex-col items-center justify-center gap-2 rounded-md border border-dashed px-4 py-6 text-sm transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
          dragging ? 'border-primary bg-primary-soft' : 'border-border text-muted-foreground hover:border-primary/40 hover:bg-primary-soft',
        )
      "
      @click="folderInput?.click()"
      @keydown.enter.prevent="folderInput?.click()"
      @keydown.space.prevent="folderInput?.click()"
      @dragover.prevent="dragging = true"
      @dragleave.prevent="dragging = false"
      @drop.prevent="onDrop"
    >
      <CloudUpload :size="20" :stroke-width="1.75" class="pointer-events-none" aria-hidden="true" />
      <span class="text-foreground">把各家的投标文件或文件夹拖到这里</span>
      <span class="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-xs">
        <span>点这里选文件夹（每家一个子文件夹）</span>
        <button
          type="button"
          class="font-medium text-primary underline-offset-4 hover:underline"
          @click.stop="fileInput?.click()"
        >
          或直接选择文件
        </button>
      </span>
    </div>
    <p class="mt-2 text-xs leading-[1.6] text-muted-foreground">
      拖整个文件夹：每个子文件夹是一家投标人，文件夹名就是投标人名称，文件归到该家名下。
      直接拖文件：按文件名认投标人（如“投标文件-上海某公司.docx”），认不出的在下面选一下。
    </p>

    <div v-if="scanning || archiving" class="mt-3" role="status" aria-live="polite">
      <Alert tone="info" :icon="LoaderCircle">
        <p class="flex items-center gap-2">
          <LoaderCircle :size="16" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
          {{ scanning ? '正在读取文件夹结构…' : '正在按文件夹名建档…' }}
        </p>
      </Alert>
    </div>

    <div v-if="failure" class="mt-3">
      <Alert tone="error">
        <p class="text-xs leading-[1.6]">{{ failure }}</p>
      </Alert>
    </div>

    <!-- 散落文件：认出来的预填好，认不出的让人选；确认后一键建档上传 -->
    <div v-if="pending.length" class="mt-3 rounded-md border border-border bg-card p-3.5">
      <p class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] font-medium text-foreground">
        <FileText :size="14" :stroke-width="1.75" class="shrink-0 text-primary" aria-hidden="true" />
        识别到 {{ pending.length }} 份文件，确认归到哪一家后上传
      </p>
      <ul class="mt-2.5 flex flex-col gap-2">
        <li v-for="(row, index) in pending" :key="index" class="grid grid-cols-[minmax(0,1fr)_240px] items-center gap-3">
          <span class="min-w-0 truncate text-[13px] text-foreground" :title="row.file.name">{{ row.file.name }}</span>
          <Select v-model="row.target">
            <SelectTrigger class="h-9 w-full text-xs">
              <SelectValue placeholder="选择投标人" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="none">未选择投标人</SelectItem>
              <SelectItem v-for="option in optionsOf(row)" :key="option.value" :value="option.value">{{ option.label }}</SelectItem>
            </SelectContent>
          </Select>
        </li>
      </ul>
      <div class="mt-3 flex flex-wrap items-center justify-between gap-2">
        <p class="flex items-center gap-1.5 text-xs text-muted-foreground">
          <Users :size="13" :stroke-width="1.75" aria-hidden="true" />
          选“新建”的会先建档再上传；同名的不重复建。
        </p>
        <div class="flex items-center gap-2">
          <Button variant="ghost" size="sm" @click="pending = []">取消</Button>
          <Button size="sm" :disabled="!pendingReady || archiving" @click="uploadPending">
            {{ archiving ? '正在处理…' : `建档并上传这 ${pending.length} 份` }}
          </Button>
        </div>
      </div>
    </div>

    <div v-if="groups.length" class="mt-3">
      <p class="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        <FolderPlus :size="14" :stroke-width="1.75" aria-hidden="true" />
        <span>
          识别到 {{ groups.length }} 家投标人、共 {{ totalFiles }} 份文件；新建 {{ created }} 家，项目里已有 {{ existing }} 家。
        </span>
      </p>
      <ul class="mt-2 flex flex-wrap gap-2">
        <li
          v-for="group in groups"
          :key="group.name"
          class="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-xs text-foreground"
        >
          {{ group.name }}
          <span class="tabular-nums text-muted-foreground">{{ group.files.length }} 份</span>
        </li>
      </ul>
    </div>

    <UploadQueueList :tasks="tasks" show-group @retry="retry" @cancel="cancel" @dismiss="dismiss" />

    <div v-if="tasks.length && !scanning && !archiving" class="mt-2">
      <button type="button" class="text-xs text-primary underline-offset-4 hover:underline" @click="clearFinished()">
        清掉已完成的记录
      </button>
    </div>
  </div>
</template>
