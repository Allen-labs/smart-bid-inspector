<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { CloudUpload, FolderPlus, LoaderCircle } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'

import UploadQueueList from '@/components/wizard/UploadQueueList.vue'
import { Alert } from '@/components/ui/alert'
import { useUploadQueue } from '@/composables/useUploadQueue'
import { errorText } from '@/lib/api'
import { biddersApi } from '@/lib/api/project'
import type { FolderGroup, FolderScan } from '@/lib/types'
import { cn } from '@/lib/utils'

// 整文件夹拖入：按子文件夹名识别投标人，批量建档，再把每家的文件传到该家名下。
const props = defineProps<{ projectId: string }>()

const queryClient = useQueryClient()
const { tasks, upload, retry, cancel, dismiss, clearFinished } = useUploadQueue(() => props.projectId)

const input = ref<HTMLInputElement | null>(null)
const dragging = ref(false)
const scanning = ref(false)
const archiving = ref(false)
const failure = ref('')
const scan = ref<FolderScan | null>(null)
const created = ref(0)
const existing = ref(0)

const groups = computed(() => scan.value?.groups ?? [])
const loose = computed(() => scan.value?.loose ?? [])
const totalFiles = computed(() => groups.value.reduce((sum, group) => sum + group.files.length, 0))

onMounted(() => {
  // 选文件夹的能力靠这个属性：写进模板会报类型错，挂载时补上
  input.value?.setAttribute('webkitdirectory', '')
  input.value?.setAttribute('directory', '')
})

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
  scanning.value = true
  try {
    scan.value = entries ? await scanEntries(entries) : scanRelativePaths(files)
  } catch (error) {
    failure.value = `没有读出文件夹结构：${errorText(error)}。可以改用“选择文件夹”，或先新增投标人再逐家上传。`
    scan.value = null
  } finally {
    scanning.value = false
  }
  if (scan.value) await archiveAndUpload()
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
    // 批量接口的返回形状可能与契约有出入：以项目里实际的投标人名单为准，名称对得上就传
    const all = (await biddersApi.list(props.projectId)).items ?? []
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
    if (missing.length) failure.value = `这几家没有建档成功：${missing.join('、')}。可以手动新增投标人后再上传。`
    void queryClient.invalidateQueries({ queryKey: ['project', props.projectId] })
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
  } catch (error) {
    failure.value = `投标人没有建档成功：${errorText(error)}`
  } finally {
    archiving.value = false
  }
}

function onDrop(event: DragEvent) {
  dragging.value = false
  const transfer = event.dataTransfer
  if (!transfer) return
  // 条目必须在事件处理里同步取走：处理函数一返回，浏览器就把它们清空了
  const items = Array.from(transfer.items ?? [])
  const entries = items.map((item) => item.webkitGetAsEntry?.() ?? null).filter((entry): entry is FileSystemEntry => entry !== null)
  const files = Array.from(transfer.files ?? [])
  void handle(files, entries.length ? entries : null)
}

function onChange(event: Event) {
  const element = event.target as HTMLInputElement
  const files = Array.from(element.files ?? [])
  element.value = ''
  if (files.length) void handle(files, null)
}
</script>

<template>
  <div>
    <input ref="input" type="file" multiple class="sr-only" aria-label="选择文件夹" @change="onChange" />
    <div
      role="button"
      tabindex="0"
      aria-label="把各家投标文件的文件夹拖到这里，或点击选择文件夹"
      :class="
        cn(
          'flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed px-4 py-6 text-sm transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
          dragging ? 'border-primary bg-primary-soft' : 'border-border text-muted-foreground hover:border-primary/40 hover:bg-primary-soft',
        )
      "
      @click="input?.click()"
      @keydown.enter.prevent="input?.click()"
      @keydown.space.prevent="input?.click()"
      @dragover.prevent="dragging = true"
      @dragleave.prevent="dragging = false"
      @drop.prevent="onDrop"
    >
      <CloudUpload :size="20" :stroke-width="1.75" class="pointer-events-none" aria-hidden="true" />
      <span class="text-foreground">把各家投标文件的文件夹拖到这里，或点击选择文件夹</span>
    </div>
    <p class="mt-2 text-xs leading-[1.6] text-muted-foreground">
      每个子文件夹是一家投标人，文件夹名当作投标人名称；文件夹里的文件会归到该家名下。项目里已经有同名投标人时不重复建档。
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
      <p v-if="loose.length" class="mt-2 text-xs leading-[1.6] text-muted-foreground">
        有 {{ loose.length }} 份文件不在任何子文件夹里，没有自动归入投标人：{{ loose.slice(0, 3).map((file) => file.name).join('、') }}<template v-if="loose.length > 3"> 等</template>。需要的话先新增投标人，再手动上传。
      </p>
    </div>

    <UploadQueueList :tasks="tasks" show-group @retry="retry" @cancel="cancel" @dismiss="dismiss" />

    <div v-if="tasks.length && !scanning && !archiving" class="mt-2">
      <button type="button" class="text-xs text-primary underline-offset-4 hover:underline" @click="clearFinished()">
        清掉已完成的记录
      </button>
    </div>
  </div>
</template>
