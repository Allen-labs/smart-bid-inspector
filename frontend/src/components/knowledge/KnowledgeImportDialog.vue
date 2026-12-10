<script setup lang="ts">
/**
 * 知识库导入：新建一条条目，或从文件导入（文件由后端解析成条目）。
 *
 * 两种方式都调真接口：
 * - 新建条目 → POST /api/knowledge/items（草稿），随后可提交审核、审核、发布；
 * - 从文件导入 → POST /api/kb/documents（后端解析、切块、入库，返回入库的篇数与切块数）；
 *   法规类文件另外走 /api/knowledge/items（带文件），这样能进入待审队列。
 * 保存后落到哪个状态、下一步谁做什么，界面照实写，不写“之后就好了”。
 */
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { CheckCircle2, CircleAlert, FileUp, LoaderCircle, PenLine } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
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
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { errorText } from '@/lib/api'
import { kbApi, knowledgeApi } from '@/lib/api/knowledge'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ 'update:open': [value: boolean]; imported: [] }>()

const queryClient = useQueryClient()

const mode = ref<'item' | 'file'>('item')

/** 图片与 PDF 之外都交给后端解析：能上传的格式由后端解析器注册表决定 */
const ACCEPT = '.docx,.pdf,.md,.txt,.csv,.xlsx,.html,.htm,.json'

/* ---------------- 新建条目 ---------------- */

const KIND_OPTIONS = [
  { value: 'policy', label: '内部制度', collection: 'policy', layer: 'shared' },
  { value: 'company', label: '企业资料', collection: 'company', layer: 'shared' },
  { value: 'regulation', label: '法规', collection: 'regulation', layer: 'shared' },
  { value: 'standard', label: '标准', collection: 'standard', layer: 'shared' },
  { value: 'case', label: '案例', collection: 'case', layer: 'shared' },
  { value: 'term', label: '术语', collection: 'term', layer: 'shared' },
] as const

type KindValue = (typeof KIND_OPTIONS)[number]['value']

const form = ref({ kind: 'policy' as KindValue, name: '', summary: '', body: '', source: '' })
const canSave = computed(() => form.value.name.trim().length > 0 && form.value.body.trim().length > 0)

const saveItem = useMutation({
  mutationFn: async () => {
    const kind = KIND_OPTIONS.find((item) => item.value === form.value.kind) ?? KIND_OPTIONS[0]
    return knowledgeApi.create({
      collection: kind.collection,
      layer: kind.layer,
      title: form.value.name.trim(),
      source: form.value.source.trim() || undefined,
      content: [form.value.summary.trim(), form.value.body.trim()].filter(Boolean).join('\n\n'),
    })
  },
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['knowledge'] })
    emit('imported')
    emit('update:open', false)
    toast.success('已保存为草稿', { description: '草稿要提交复核、通过之后才会进入检索；在「待审」里能接着处理。' })
    form.value = { kind: form.value.kind, name: '', summary: '', body: '', source: '' }
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

/* ---------------- 从文件导入 ---------------- */

const file = ref<File | null>(null)
const collection = ref('policy')
const fileTitle = ref('')

const COLLECTIONS = [
  { value: 'policy', label: '内部制度' },
  { value: 'company', label: '企业资料' },
  { value: 'regulation', label: '法规' },
  { value: 'standard', label: '标准' },
  { value: 'example', label: '范例' },
  { value: 'case', label: '案例' },
  { value: 'term', label: '术语' },
]

const MAX_BYTES = 50 * 1024 * 1024

const fileCheck = computed(() => {
  if (!file.value) return null
  if (file.value.size > MAX_BYTES) return { ok: false, text: `文件 ${(file.value.size / 1024 / 1024).toFixed(1)} MB，超过 50 MB 上限，请拆分后再传` }
  if (!/\.(docx|pdf|md|txt|csv|xlsx|html|htm|json)$/i.test(file.value.name)) {
    return { ok: false, text: '这个格式解析不了，请换 docx / pdf / md / txt / csv / xlsx / html / json' }
  }
  return { ok: true, text: `将解析并切块入库，落到「${COLLECTIONS.find((item) => item.value === collection.value)?.label ?? collection.value}」集合` }
})

const importFile = useMutation({
  mutationFn: () => {
    if (!file.value) throw new Error('还没有选文件')
    return kbApi.importDocument({ file: file.value, collection: collection.value, title: fileTitle.value.trim() || file.value.name })
  },
  onSuccess: (document) => {
    void queryClient.invalidateQueries({ queryKey: ['knowledge'] })
    emit('imported')
    emit('update:open', false)
    toast.success(`「${document.title}」已入库`, { description: `切出 ${document.chunk_count} 段，检索时能被引用；原文可以随时打开核对。` })
    file.value = null
    fileTitle.value = ''
  },
  onError: (error) => toast.error('导入失败', { description: errorText(error) }),
})

function pick(event: Event) {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] ?? null
}

const busy = computed(() => saveItem.isPending.value || importFile.isPending.value)

watch(
  () => props.open,
  (value) => {
    if (value) return
    file.value = null
    fileTitle.value = ''
  },
)
</script>

<template>
  <Dialog :open="open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-[640px]">
      <DialogHeader>
        <DialogTitle>导入知识</DialogTitle>
        <DialogDescription>内部制度、企业资料与法规都可以从这里进来；新条目先进草稿，通过复核后才进检索。</DialogDescription>
      </DialogHeader>

      <!-- 两种导入方式 -->
      <div class="inline-flex self-start rounded-sm border border-border bg-muted/40 p-0.5">
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-[13px] font-medium transition-colors"
          :class="mode === 'item' ? 'bg-card text-primary shadow-card' : 'text-muted-foreground hover:text-foreground'"
          @click="mode = 'item'"
        >
          <PenLine :size="14" :stroke-width="1.75" aria-hidden="true" />
          新建条目
        </button>
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-[13px] font-medium transition-colors"
          :class="mode === 'file' ? 'bg-card text-primary shadow-card' : 'text-muted-foreground hover:text-foreground'"
          @click="mode = 'file'"
        >
          <FileUp :size="14" :stroke-width="1.75" aria-hidden="true" />
          从文件导入
        </button>
      </div>

      <!-- 新建条目 -->
      <div v-if="mode === 'item'" class="grid gap-3.5">
        <div class="grid gap-3 sm:grid-cols-2">
          <div class="grid gap-1.5">
            <Label class="text-[13px]">类型</Label>
            <Select v-model="form.kind">
              <SelectTrigger class="h-10 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="option in KIND_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="grid gap-1.5">
            <Label for="kb-source" class="text-[13px]">出处（可以不填）</Label>
            <Input id="kb-source" v-model="form.source" class="h-10" placeholder="法规名称、文件编号或本单位口径" />
          </div>
        </div>
        <div class="grid gap-1.5">
          <Label for="kb-name" class="text-[13px]">名称</Label>
          <Input id="kb-name" v-model="form.name" class="h-10" :placeholder="form.kind === 'regulation' ? '如：《招标投标法实施条例》第四十条' : '如：本单位采购文件复核口径（2026 版）'" />
        </div>
        <div class="grid gap-1.5">
          <Label for="kb-summary" class="text-[13px]">一句话说明</Label>
          <Input id="kb-summary" v-model="form.summary" class="h-10" placeholder="这条知识解决什么问题，一句话讲清" />
        </div>
        <div class="grid gap-1.5">
          <Label for="kb-body" class="text-[13px]">正文</Label>
          <Textarea id="kb-body" v-model="form.body" rows="5" placeholder="识别信号、需要的数据、排除项、依据与出处" />
        </div>
        <p class="text-[12px] leading-[1.6] text-muted-foreground">
          保存后状态是「草稿」；提交复核并由复核人通过后才进检索，草稿与待审的内容不会出现在分析结论里。
        </p>
      </div>

      <!-- 从文件导入 -->
      <div v-else class="grid gap-3.5">
        <label
          class="flex cursor-pointer flex-col items-center justify-center rounded-md border border-dashed border-line-strong px-6 py-9 text-center transition-colors hover:border-primary hover:bg-primary-soft/30"
        >
          <FileUp :size="22" :stroke-width="1.6" class="text-muted-foreground" aria-hidden="true" />
          <span class="mt-3 text-[13px] font-medium text-foreground">{{ file ? file.name : '选择文件，或把文件拖到这里' }}</span>
          <span class="mt-1 text-[12px] text-muted-foreground">docx / pdf / md / txt / csv / xlsx / html / json，单个不超过 50 MB</span>
          <input type="file" :accept="ACCEPT" class="sr-only" @change="pick" />
        </label>

        <div class="grid gap-3 sm:grid-cols-2">
          <div class="grid gap-1.5">
            <Label class="text-[13px]">归到哪一类</Label>
            <Select v-model="collection">
              <SelectTrigger class="h-10 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="item in COLLECTIONS" :key="item.value" :value="item.value">{{ item.label }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div class="grid gap-1.5">
            <Label for="kb-file-title" class="text-[13px]">标题（不填就用文件名）</Label>
            <Input id="kb-file-title" v-model="fileTitle" class="h-10" placeholder="如：2026 年政府采购法规汇编" />
          </div>
        </div>

        <p v-if="fileCheck" class="flex items-start gap-1.5 text-[12px] leading-[1.6]" :class="fileCheck.ok ? 'text-muted-foreground' : 'text-grade-high'">
          <component :is="fileCheck.ok ? CheckCircle2 : CircleAlert" :size="14" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          {{ fileCheck.text }}
        </p>
        <p class="flex items-start gap-1.5 rounded-md border border-border bg-muted/50 px-3.5 py-2.5 text-[12px] leading-[1.65] text-muted-foreground">
          <CircleAlert :size="14" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          导入时后端会解析正文、按段落切块：PDF、Word、Excel 按版面与表格解析，纯文本、网页、JSON 按段落解析，
          切出的每一段都可被检索命中；原件一并保存，检索命中后可直接打开核对。
        </p>
      </div>

      <DialogFooter>
        <Button variant="outline" :disabled="busy" @click="emit('update:open', false)">取消</Button>
        <Button v-if="mode === 'item'" :disabled="!canSave || busy" @click="saveItem.mutate()">
          <LoaderCircle v-if="saveItem.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
          {{ saveItem.isPending.value ? '正在保存…' : '保存为草稿' }}
        </Button>
        <Button v-else :disabled="!file || !fileCheck?.ok || busy" @click="importFile.mutate()">
          <LoaderCircle v-if="importFile.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
          {{ importFile.isPending.value ? '正在解析…' : '导入并入库' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
