<script setup lang="ts">
/**
 * 材料行的操作：替换为新版本、改标题、改归属投标人、删除。
 * 四个动作都真的改库：替换走上传接口并带上新版本号，改名与改归属走 PATCH，删除走 DELETE。
 * 删除是不可逆的，先在这里二次确认，并写明删了之后会怎样。
 */
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { FileUp, MoreHorizontal, PencilLine, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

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
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { errorText } from '@/lib/api'
import { documentsApi } from '@/lib/api/project'
import { formatTime } from '@/lib/format'
import { useUploadQueue } from '@/composables/useUploadQueue'
import type { Bidder, Document, DocumentRole } from '@/lib/types/project'

const props = defineProps<{
  projectId: string
  document: Document
  role: DocumentRole
  bidders: Bidder[]
  /** 没有材料管理权限时只读 */
  canEdit: boolean
}>()

const queryClient = useQueryClient()
const queue = useUploadQueue(() => props.projectId)
const fileInput = ref<HTMLInputElement | null>(null)

function refresh() {
  for (const key of ['materials', 'project', 'projects']) void queryClient.invalidateQueries({ queryKey: [key] })
  void queryClient.invalidateQueries({ queryKey: ['materials', props.projectId] })
}

/* ---------------- 替换为新版本 ---------------- */

function pickVersion() {
  fileInput.value?.click()
}

function onVersionPicked(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  // 同一份材料（角色 + 投标人 + 标题）以新版本上传，分析只取最新一版
  queue.upload([file], props.role, props.document.bidder_id, null, {
    version: props.document.version + 1,
    title: props.document.title,
  })
  toast.success(`正在上传《${file.name}》作为第 ${props.document.version + 1} 版`, {
    description: '同一份材料以新版本上传后，下一次分析只读最新这一版。',
  })
  window.setTimeout(refresh, 2500)
}

/* ---------------- 改名与改归属 ---------------- */

const editOpen = ref(false)
const title = ref('')
const bidderId = ref('')

function openEdit() {
  title.value = props.document.title
  bidderId.value = props.document.bidder_id ?? ''
  editOpen.value = true
}

const save = useMutation({
  mutationFn: () =>
    documentsApi.update(props.projectId, props.document.id, {
      title: title.value.trim(),
      ...(props.role === 'bid' ? { bidder_id: bidderId.value || null } : {}),
    }),
  onSuccess: () => {
    editOpen.value = false
    refresh()
    toast.success('已保存', { description: '解析状态已回落为待解析，下一次分析会重新读这份材料。' })
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

/* ---------------- 删除 ---------------- */

const deleteOpen = ref(false)
const remove = useMutation({
  mutationFn: () => documentsApi.remove(props.projectId, props.document.id),
  onSuccess: () => {
    deleteOpen.value = false
    refresh()
    toast.success('已删除这份材料', { description: '已出的分析结论不变；需要时重新分析一次即可按现有材料重算。' })
  },
  onError: (error) => toast.error('删除失败', { description: errorText(error) }),
})

const isBidderScoped = computed(() => props.role === 'bid')
</script>

<template>
  <div v-if="canEdit" @click.stop>
    <input ref="fileInput" type="file" class="sr-only" @change="onVersionPicked" />
    <DropdownMenu>
      <DropdownMenuTrigger as-child>
        <Button variant="ghost" size="xs" class="text-muted-foreground" aria-label="材料操作">
          <MoreHorizontal :size="15" :stroke-width="1.75" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" class="w-52">
        <DropdownMenuItem class="gap-2" @click="pickVersion">
          <FileUp :size="14" :stroke-width="1.75" />
          替换为新版本
        </DropdownMenuItem>
        <DropdownMenuItem class="gap-2" @click="openEdit">
          <PencilLine :size="14" :stroke-width="1.75" />
          改标题<template v-if="isBidderScoped">或归属</template>
        </DropdownMenuItem>
        <DropdownMenuItem class="gap-2 text-grade-high focus:text-grade-high" @click="deleteOpen = true">
          <Trash2 :size="14" :stroke-width="1.75" />
          删除这份材料
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>

    <!-- 改名与改归属 -->
    <Dialog v-model:open="editOpen">
      <DialogContent class="sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle>修改材料信息</DialogTitle>
          <DialogDescription>只改材料的标题与归属，文件本身要换请用“替换为新版本”。</DialogDescription>
        </DialogHeader>
        <div class="grid gap-3.5">
          <div class="grid gap-1.5">
            <Label for="doc-title" class="text-[13px]">标题</Label>
            <Input id="doc-title" v-model="title" class="h-10" placeholder="如：招标文件、技术标、商务标" />
            <p class="text-xs leading-5 text-muted-foreground">同一角色、同一投标人、同一标题的多份文件，分析只取最新一版。</p>
          </div>
          <div v-if="isBidderScoped" class="grid gap-1.5">
            <Label class="text-[13px]">归属投标人</Label>
            <Select v-model="bidderId">
              <SelectTrigger class="h-10 w-full">
                <SelectValue placeholder="选择投标人" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="bidder in bidders" :key="bidder.id" :value="bidder.id">{{ bidder.name }}</SelectItem>
              </SelectContent>
            </Select>
            <p v-if="!bidders.length" class="text-xs leading-5 text-grade-suspect">这个项目还没有投标人，先在材料页新增一家。</p>
          </div>
          <dl class="grid grid-cols-2 gap-x-4 gap-y-1.5 rounded-md bg-muted/50 px-3.5 py-3 text-xs text-muted-foreground">
            <dt>原文件名</dt>
            <dd class="truncate text-foreground" :title="document.file_name">{{ document.file_name }}</dd>
            <dt>当前版本</dt>
            <dd class="num text-foreground">第 {{ document.version }} 版</dd>
            <dt>上传时间</dt>
            <dd class="num text-foreground">{{ formatTime(document.created_at) }}</dd>
          </dl>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="editOpen = false">取消</Button>
          <Button :disabled="save.isPending.value || !title.trim()" @click="save.mutate()">
            {{ save.isPending.value ? '正在保存…' : '保存' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 删除：二次确认，写明后果 -->
    <Dialog v-model:open="deleteOpen">
      <DialogContent class="sm:max-w-[480px]">
        <DialogHeader>
          <DialogTitle>删除这份材料</DialogTitle>
          <DialogDescription>
            将删除《{{ document.file_name }}》及其原件文件。这一步不可撤销。
          </DialogDescription>
        </DialogHeader>
        <p class="rounded-md bg-muted/60 px-3.5 py-3 text-[13px] leading-[1.7] text-muted-foreground">
          已经出过的分析结论与报告保持不变，它们记的是当时的证据；需要按现有材料重算时，在分析页点「重新分析」。
          这份材料沉淀进知识库的条目不会自动删，需要时在知识库页单独处理。
        </p>
        <DialogFooter>
          <Button variant="outline" @click="deleteOpen = false">取消</Button>
          <Button variant="destructive" :disabled="remove.isPending.value" @click="remove.mutate()">
            {{ remove.isPending.value ? '正在删除…' : '删除' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
