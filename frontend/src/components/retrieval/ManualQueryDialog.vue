<script setup lang="ts">
/** 人工查询登记：项目（可不选）、企业名称、检索源、数据截至日期、查到了什么、存证文件名（可留空）。 */
import { computed, ref, watch } from 'vue'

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
import type { ManualQueryInput, RetrievalSource } from '@/lib/types/agent'

const props = defineProps<{
  sources: RetrievalSource[]
  projects: Array<{ id: string; name: string }>
  saving: boolean
  /** 从某个检索源的“登记结果”进来时，预选这个源 */
  preselect?: string | null
}>()

const emit = defineEmits<{ submit: [input: ManualQueryInput] }>()

const open = defineModel<boolean>('open', { default: false })


const NO_PROJECT = '__none__'

const form = ref({
  projectId: NO_PROJECT,
  company: '',
  sourceId: '',
  dataAsOf: '',
  summary: '',
  attachment: '',
})

function today(): string {
  const now = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

watch(open, (value) => {
  if (!value) return
  form.value = {
    projectId: NO_PROJECT,
    company: '',
    // 从某个检索源的“登记结果”进来时预选它，否则用第一个
    sourceId: props.preselect || props.sources[0]?.id || '',
    dataAsOf: today(),
    summary: '',
    attachment: '',
  }
})

const summaryLength = computed(() => form.value.summary.trim().length)
const canSubmit = computed(
  () =>
    form.value.company.trim().length > 0 &&
    form.value.sourceId.length > 0 &&
    form.value.dataAsOf.length > 0 &&
    summaryLength.value > 0,
)

function submit() {
  if (!canSubmit.value || props.saving) return
  emit('submit', {
    project_id: form.value.projectId === NO_PROJECT ? null : form.value.projectId,
    company: form.value.company.trim(),
    source_id: form.value.sourceId,
    data_as_of: form.value.dataAsOf,
    summary: form.value.summary.trim(),
    attachment_name: form.value.attachment.trim() || null,
  })
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>人工查询登记</DialogTitle>
        <DialogDescription>把人工在外部系统查到的结果登记进来，附上存证文件名，复核与分析时可以引用。</DialogDescription>
      </DialogHeader>

      <div class="grid gap-4 sm:grid-cols-2">
        <div class="space-y-1.5 sm:col-span-2">
          <Label for="mq-project">项目（可以不选）</Label>
          <Select v-model="form.projectId">
            <SelectTrigger id="mq-project" class="w-full" aria-label="选择项目">
              <SelectValue placeholder="不关联项目" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem :value="NO_PROJECT">不关联项目</SelectItem>
              <SelectItem v-for="project in props.projects" :key="project.id" :value="project.id">
                {{ project.name }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div class="space-y-1.5">
          <Label for="mq-company">企业名称</Label>
          <Input id="mq-company" v-model="form.company" placeholder="填查询的企业全名" autocomplete="off" />
        </div>

        <div class="space-y-1.5">
          <Label for="mq-source">检索源</Label>
          <Select v-model="form.sourceId">
            <SelectTrigger id="mq-source" class="w-full" aria-label="选择检索源">
              <SelectValue placeholder="选择检索源" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="source in props.sources" :key="source.id" :value="source.id">
                {{ source.name }}
              </SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div class="space-y-1.5 sm:col-span-2">
          <Label for="mq-asof">数据截至日期</Label>
          <Input id="mq-asof" v-model="form.dataAsOf" type="date" class="tabular-nums" />
          <p class="text-xs leading-[1.6] text-muted-foreground">查询结果对应哪一天的数据。超过三个月的要重查。</p>
        </div>

        <div class="space-y-1.5 sm:col-span-2">
          <Label for="mq-summary">查到了什么</Label>
          <Textarea id="mq-summary" v-model="form.summary" rows="4" placeholder="用一两句写清结果，供分析引用" />
        </div>

        <div class="space-y-1.5 sm:col-span-2">
          <Label for="mq-attachment">存证文件名（可以留空）</Label>
          <Input id="mq-attachment" v-model="form.attachment" placeholder="例如：企业登记信息查询结果-20261209.pdf" autocomplete="off" />
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="open = false">取消</Button>
        <Button :disabled="!canSubmit || props.saving" @click="submit">
          {{ props.saving ? '正在登记…' : '登记' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
