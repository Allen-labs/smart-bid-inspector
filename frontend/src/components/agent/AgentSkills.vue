<script setup lang="ts">
/**
 * 智能体技能：每一条是一段可开关的提示词扩展，改了即时生效。
 * 支持导入 JSON / Markdown / TXT 技能文件，或直接新建技能。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Check, FileUp, LoaderCircle, Plus, Puzzle, Save } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { errorText } from '@/lib/api'
import { assistantConfigApi, type AssistantSkill } from '@/lib/api/assistantConfig'

const props = defineProps<{ canConfigure: boolean }>()
const queryClient = useQueryClient()

const skillsQuery = useQuery({
  queryKey: ['assistant', 'skills'],
  queryFn: () => assistantConfigApi.skills(),
  retry: false,
})

const skills = computed<AssistantSkill[]>(() => skillsQuery.data.value ?? [])

const editing = ref<string | null>(null)
const promptDraft = ref('')

function edit(skill: AssistantSkill) {
  editing.value = skill.key
  promptDraft.value = skill.prompt
}

const saveMutation = useMutation({
  mutationFn: (body: { key: string; enabled?: boolean; prompt?: string }) => assistantConfigApi.updateSkill(body.key, body),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['assistant', 'skills'] })
    editing.value = null
    toast.success('技能已保存；下一次提问就按新要求作答')
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

function toggle(skill: AssistantSkill, enabled: boolean) {
  saveMutation.mutate({ key: skill.key, enabled })
}

/* ---------------------------------- 导入 / 新建技能 ---------------------------------- */

const importOpen = ref(false)
const importedFile = ref('')
const draft = ref({ name: '', description: '', prompt: '', enabled: true })

const createMutation = useMutation({
  mutationFn: () =>
    assistantConfigApi.createSkill({
      name: draft.value.name.trim(),
      description: draft.value.description.trim(),
      prompt: draft.value.prompt.trim(),
      enabled: draft.value.enabled,
    }),
  onSuccess: (created) => {
    void queryClient.invalidateQueries({ queryKey: ['assistant', 'skills'] })
    importOpen.value = false
    toast.success(`技能「${created.name}」已导入${created.enabled ? '并启用' : '，可在列表中开启'}`)
    draft.value = { name: '', description: '', prompt: '', enabled: true }
    importedFile.value = ''
  },
  onError: (error) => toast.error('导入技能失败', { description: errorText(error) }),
})

function openImport() {
  draft.value = { name: '', description: '', prompt: '', enabled: true }
  importedFile.value = ''
  importOpen.value = true
}

function readSkillFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  importedFile.value = file.name
  const reader = new FileReader()
  reader.onload = () => {
    const text = String(reader.result ?? '')
    try {
      const parsed = JSON.parse(text)
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        const row = parsed as Record<string, unknown>
        draft.value = {
          name: String(row.name ?? file.name.replace(/\.[^.]+$/, '')),
          description: String(row.description ?? ''),
          prompt: String(row.prompt ?? row.content ?? text),
          enabled: row.enabled === undefined ? true : Boolean(row.enabled),
        }
        return
      }
    } catch {
      // 纯文本 / Markdown 按提示词导入
    }
    draft.value = {
      name: file.name.replace(/\.[^.]+$/, ''),
      description: `从文件 ${file.name} 导入`,
      prompt: text.trim(),
      enabled: true,
    }
  }
  reader.readAsText(file)
  input.value = ''
}

watch(skills, (list) => {
  if (editing.value && !list.some((item) => item.key === editing.value)) editing.value = null
})
</script>

<template>
  <div class="grid gap-4">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <p class="max-w-3xl text-[13px] leading-[1.7] text-muted-foreground">
        技能是助手“怎么答”的要求，拼进系统提示词后即时生效。
        <span class="text-foreground">工具</span>决定助手能去查什么，<span class="text-foreground">技能</span>决定查到之后怎么组织回答。
      </p>
      <Button v-if="canConfigure" size="sm" variant="outline" class="shrink-0" @click="openImport">
        <FileUp :size="14" :stroke-width="1.75" aria-hidden="true" />
        导入技能
      </Button>
    </div>

    <div v-if="skillsQuery.isPending.value" class="space-y-2">
      <div v-for="index in 4" :key="index" class="h-28 animate-pulse rounded-md bg-muted" />
    </div>

    <article
      v-for="skill in skills"
      v-else
      :key="skill.key"
      class="rounded-md border border-border bg-card"
      :class="skill.enabled ? 'border-primary/30' : ''"
    >
      <header class="flex flex-wrap items-start justify-between gap-3 px-4 py-3.5">
        <div class="flex min-w-0 gap-3">
          <span
            class="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-sm"
            :class="skill.enabled ? 'bg-primary-soft text-primary' : 'bg-muted text-muted-foreground'"
          >
            <Puzzle :size="14" :stroke-width="1.75" aria-hidden="true" />
          </span>
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <p class="text-[13px] font-medium text-foreground">{{ skill.name }}</p>
              <span v-if="skill.builtin" class="rounded-full bg-muted px-1.5 py-0.5 text-[12px] text-muted-foreground">内置</span>
              <span v-else class="rounded-full bg-primary-soft px-1.5 py-0.5 text-[12px] text-primary">自定义</span>
              <span v-if="skill.enabled" class="inline-flex items-center gap-1 text-[12px] text-primary">
                <Check :size="12" :stroke-width="2" aria-hidden="true" />
                已启用
              </span>
            </div>
            <p class="mt-1 text-xs leading-[1.65] text-muted-foreground">{{ skill.description }}</p>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <Button v-if="canConfigure" variant="ghost" size="xs" @click="editing === skill.key ? (editing = null) : edit(skill)">
            {{ editing === skill.key ? '收起' : '改提示词' }}
          </Button>
          <Switch
            :model-value="skill.enabled"
            :disabled="!canConfigure || saveMutation.isPending.value"
            :aria-label="`启用技能：${skill.name}`"
            @update:model-value="(value) => toggle(skill, Boolean(value))"
          />
        </div>
      </header>

      <div v-if="editing === skill.key" class="border-t border-border px-4 py-3.5">
        <label class="text-xs font-medium text-muted-foreground">提示词（拼在系统提示词后面，按这套要求作答）</label>
        <Textarea v-model="promptDraft" rows="6" class="mt-1.5 font-mono text-[13px] leading-[1.7]" />
        <div class="mt-2 flex items-center justify-end gap-2">
          <Button variant="outline" size="sm" @click="editing = null">取消</Button>
          <Button size="sm" :disabled="!promptDraft.trim() || saveMutation.isPending.value" @click="saveMutation.mutate({ key: skill.key, prompt: promptDraft })">
            <LoaderCircle v-if="saveMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <Save v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
            保存提示词
          </Button>
        </div>
      </div>
    </article>

    <p v-if="!canConfigure" class="text-xs text-muted-foreground">技能只有系统管理员可以导入或修改；当前账号只读。</p>

    <Dialog v-model:open="importOpen">
      <DialogContent class="sm:max-w-[640px]">
        <DialogHeader>
          <DialogTitle>导入或新建技能</DialogTitle>
          <DialogDescription>上传 JSON / Markdown / TXT 技能文件，或直接填写名称与提示词；保存后立即加入技能列表。</DialogDescription>
        </DialogHeader>
        <div class="grid gap-3">
          <label class="flex cursor-pointer items-center justify-between gap-3 rounded-md border border-dashed border-line-strong px-4 py-3 transition-colors hover:border-primary hover:bg-primary-soft/30">
            <span class="flex min-w-0 items-center gap-2 text-[13px] text-foreground">
              <FileUp :size="15" :stroke-width="1.75" class="shrink-0 text-muted-foreground" aria-hidden="true" />
              <span class="truncate">{{ importedFile || '选择技能文件（.json / .md / .txt）' }}</span>
            </span>
            <span class="shrink-0 text-xs text-primary">选择文件</span>
            <input type="file" accept=".json,.md,.txt" class="sr-only" @change="readSkillFile" />
          </label>
          <div class="grid gap-1.5">
            <Label for="skill-import-name" class="text-[13px]">技能名称</Label>
            <Input id="skill-import-name" v-model="draft.name" class="h-9" placeholder="如：招投标法规依据核对" />
          </div>
          <div class="grid gap-1.5">
            <Label for="skill-import-desc" class="text-[13px]">一句话说明</Label>
            <Input id="skill-import-desc" v-model="draft.description" class="h-9" placeholder="这条技能约束助手怎样组织回答" />
          </div>
          <div class="grid gap-1.5">
            <Label for="skill-import-prompt" class="text-[13px]">提示词</Label>
            <Textarea id="skill-import-prompt" v-model="draft.prompt" rows="7" class="font-mono text-[13px] leading-[1.7]" placeholder="粘贴或编辑技能提示词；导入文件时会自动填入" />
          </div>
          <label class="flex items-center gap-2 text-[13px] text-foreground">
            <input v-model="draft.enabled" type="checkbox" class="size-4 accent-[#2f5bd8]" />
            保存后立即启用
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="importOpen = false">取消</Button>
          <Button :disabled="!draft.name.trim() || !draft.prompt.trim() || createMutation.isPending.value" @click="createMutation.mutate()">
            <LoaderCircle v-if="createMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <Plus v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
            {{ createMutation.isPending.value ? '保存中…' : '保存技能' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>