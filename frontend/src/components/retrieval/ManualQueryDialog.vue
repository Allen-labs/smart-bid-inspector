<script setup lang="ts">
/** 人工查询登记：项目、企业名称、检索源、查到了什么、存证文件名（可留空）。
 * 后端的人工查询任务挂在项目上（POST /projects/{id}/verifications），所以项目必选；
 * 任务本身不存「数据截至日期」，表单里就不放这个字段，免得填了没存。 */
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

const form = ref({
  projectId: '',
  company: '',
  sourceId: '',
  summary: '',
  attachment: '',
})

watch(open, (value) => {
  if (!value) return
  form.value = {
    // 项目必选：默认带第一个项目，减少一次点击
    projectId: props.projects[0]?.id ?? '',
    company: '',
    // 从某个检索源的“登记结果”进来时预选它，否则用第一个
    sourceId: props.preselect || props.sources[0]?.id || '',
    summary: '',
    attachment: '',
  }
})

const summaryLength = computed(() => form.value.summary.trim().length)
const canSubmit = computed(
  () =>
    form.value.projectId.length > 0 &&
    form.value.company.trim().length > 0 &&
    form.value.sourceId.length > 0 &&
    summaryLength.value > 0,
)

function submit() {
  if (!canSubmit.value || props.saving) return
  emit('submit', {
    project_id: form.value.projectId,
    company: form.value.company.trim(),
    source_id: form.value.sourceId,
    // 后端的人工查询任务没有「数据截至」字段，这里只能占位；登记时间即查询时间
    data_as_of: '',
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
          <Label for="mq-project">项目</Label>
          <Select v-model="form.projectId">
            <SelectTrigger id="mq-project" class="w-full" aria-label="选择项目">
              <SelectValue placeholder="选择项目" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="project in props.projects" :key="project.id" :value="project.id">
                {{ project.name }}
              </SelectItem>
            </SelectContent>
          </Select>
          <p class="text-xs leading-[1.6] text-muted-foreground">
            人工查询登记在项目名下，复核与分析时按项目引用；还没有项目时先去「项目」里新建一个。
          </p>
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
