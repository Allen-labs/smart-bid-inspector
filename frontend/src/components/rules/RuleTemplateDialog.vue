<script setup lang="ts">
/**
 * 规则模板：查看已有的多组规则方案，或用一段自然语言生成新的规则模板。
 * 模板保存后可在项目设置的“分析设置”里指定，仅影响该项目后续新运行。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CheckCircle2, Layers, LoaderCircle, Sparkles } from '@lucide/vue'
import { ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { errorText } from '@/lib/api'
import { rulesApi } from '@/lib/api/rules'
import type { RuleTemplate } from '@/lib/types/library'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ 'update:open': [value: boolean]; created: [] }>()
const queryClient = useQueryClient()

const templatesQuery = useQuery({
  queryKey: ['rules', 'templates'],
  queryFn: () => rulesApi.templates(),
  enabled: () => props.open,
  retry: false,
})
const templates = () => templatesQuery.data.value ?? []

const text = ref('')
const name = ref('')
const lastCreated = ref<RuleTemplate | null>(null)

const createMutation = useMutation({
  mutationFn: () => rulesApi.templateFromText({ text: text.value.trim(), name: name.value.trim() }),
  onSuccess: (created) => {
    lastCreated.value = created
    text.value = ''
    name.value = ''
    void queryClient.invalidateQueries({ queryKey: ['rules', 'templates'] })
    emit('created')
    toast.success(`规则模板「${created.name}」已生成，可在项目设置中加载`)
  },
  onError: (error) => toast.error('生成模板失败', { description: errorText(error) }),
})

watch(
  () => props.open,
  (value) => {
    if (!value) lastCreated.value = null
  },
)
</script>

<template>
  <Dialog :open="open" @update:model-value="emit('update:open', $event)">
    <DialogContent class="max-h-[90vh] overflow-y-auto sm:max-w-[760px]">
      <DialogHeader>
        <DialogTitle>规则模板</DialogTitle>
        <DialogDescription>把常用的规则启停与强度组合保存为模板，项目可加载指定模板，避免不同批次相互覆盖。</DialogDescription>
      </DialogHeader>

      <section class="grid gap-2.5">
        <h3 class="flex items-center gap-1.5 text-[13px] font-semibold text-foreground">
          <Layers :size="15" :stroke-width="1.75" aria-hidden="true" />
          已有模板
        </h3>
        <div v-if="templatesQuery.isPending.value" class="space-y-2">
          <Skeleton v-for="n in 2" :key="n" class="h-16 w-full" />
        </div>
        <div v-else class="grid gap-2">
          <article
            v-for="item in templates()"
            :key="item.id"
            class="flex items-start justify-between gap-3 rounded-md border border-border bg-card px-3.5 py-3"
          >
            <div class="min-w-0">
              <p class="flex flex-wrap items-center gap-2 text-[13px] font-medium text-foreground">
                {{ item.name }}
                <span class="rounded-full bg-muted px-1.5 py-0.5 text-[12px] font-normal text-muted-foreground">{{ item.builtin ? '内置' : '自定义' }}</span>
              </p>
              <p class="mt-1 text-xs leading-[1.6] text-muted-foreground">{{ item.description }}</p>
            </div>
            <div class="shrink-0 text-right text-xs text-muted-foreground tabular-nums">
              <p>启用 {{ item.enabled_count }} 条</p>
              <p v-if="item.strong_count">强化 {{ item.strong_count }} 条</p>
            </div>
          </article>
        </div>
      </section>

      <section class="grid gap-3 rounded-md border border-border bg-muted/25 p-4">
        <div>
          <h3 class="flex items-center gap-1.5 text-[13px] font-semibold text-foreground">
            <Sparkles :size="15" :stroke-width="1.75" class="text-primary" aria-hidden="true" />
            用自然语言生成规则模板
          </h3>
          <p class="mt-1 text-xs leading-[1.6] text-muted-foreground">
            直接写关注或停用的规则，例如：“本项目重点检查同人编制、联系人一致和文件混装，评标打分规则先停用；保证金同源从严。”
          </p>
        </div>
        <div class="grid gap-1.5">
          <Label for="rule-tpl-name" class="text-[13px]">模板名称（可选）</Label>
          <Input id="rule-tpl-name" v-model="name" class="h-9" placeholder="如：照明养护项目专用模板" />
        </div>
        <div class="grid gap-1.5">
          <Label for="rule-tpl-text" class="text-[13px]">规则要求</Label>
          <Textarea id="rule-tpl-text" v-model="text" rows="4" placeholder="用中文描述要启用、停用或强化/弱化的规则或类别、规则编号" />
        </div>
        <div v-if="lastCreated" class="rounded-md border border-grade-ok-border bg-grade-ok-bg px-3.5 py-2.5 text-xs text-grade-ok">
          <span class="flex items-center gap-1.5 font-medium">
            <CheckCircle2 :size="14" :stroke-width="1.75" aria-hidden="true" />
            已生成「{{ lastCreated.name }}」：启用 {{ lastCreated.enabled_count }} 条<template v-if="lastCreated.strong_count">，强化 {{ lastCreated.strong_count }} 条</template>
          </span>
        </div>
      </section>

      <DialogFooter>
        <Button variant="outline" @click="emit('update:open', false)">关闭</Button>
        <Button :disabled="!text.trim() || createMutation.isPending.value" @click="createMutation.mutate()">
          <LoaderCircle v-if="createMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
          <Sparkles v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
          {{ createMutation.isPending.value ? '正在解析…' : '生成规则模板' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>