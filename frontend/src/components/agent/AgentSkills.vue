<script setup lang="ts">
/**
 * 智能体技能：每一条是一段可开关的提示词扩展，改了即时生效。
 *
 * 与「工具」的区别先写清楚，避免混在一起：
 * - 工具是助手能去查什么（读线索、读材料、检索知识库、读规则）；
 * - 技能是助手怎么把这些查到的内容组织成回答（逐条讲证据、口头汇报、缺件建议、四段式）。
 * 技能不是插件代码，所以能改、能开关、能立刻看到效果。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Check, LoaderCircle, Puzzle, Save } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Button } from '@/components/ui/button'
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

/** 正在编辑提示词的那一条 */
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
  onError: (error) => toast.error('没有保存成功', { description: errorText(error) }),
})

function toggle(skill: AssistantSkill, enabled: boolean) {
  saveMutation.mutate({ key: skill.key, enabled })
}

watch(skills, (list) => {
  if (editing.value && !list.some((item) => item.key === editing.value)) editing.value = null
})
</script>

<template>
  <div class="grid gap-4">
    <p class="text-[13px] leading-[1.7] text-muted-foreground">
      技能是助手“怎么答”的要求，拼进系统提示词后即时生效。
      <span class="text-foreground">工具</span>决定助手能去查什么，<span class="text-foreground">技能</span>决定查到之后怎么组织回答。
    </p>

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
              <span v-if="skill.enabled" class="inline-flex items-center gap-1 text-[12px] text-primary">
                <Check :size="12" :stroke-width="2" aria-hidden="true" />
                已启用
              </span>
            </div>
            <p class="mt-1 text-xs leading-[1.65] text-muted-foreground">{{ skill.description }}</p>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <Button
            v-if="canConfigure"
            variant="ghost"
            size="xs"
            @click="editing === skill.key ? (editing = null) : edit(skill)"
          >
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
        <Textarea v-model="promptDraft" rows="6" class="mt-1.5 font-mono text-[12.5px] leading-[1.7]" />
        <div class="mt-2 flex items-center justify-end gap-2">
          <Button variant="outline" size="sm" @click="editing = null">取消</Button>
          <Button
            size="sm"
            :disabled="!promptDraft.trim() || saveMutation.isPending.value"
            @click="saveMutation.mutate({ key: skill.key, prompt: promptDraft })"
          >
            <LoaderCircle v-if="saveMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <Save v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
            保存提示词
          </Button>
        </div>
      </div>
    </article>

    <p v-if="!canConfigure" class="text-xs text-muted-foreground">技能只有系统管理员可以改；这一页只能看。</p>
  </div>
</template>
