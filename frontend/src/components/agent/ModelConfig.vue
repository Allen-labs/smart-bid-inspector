<script setup lang="ts">
/**
 * 模型配置：按分析任务配置的模型。可以改模型名称、开关、点“检查连通”。
 * 界面上只出现配置的模型名称，不出现任何内部编号或地址。
 */
import { Check, LoaderCircle, PlugZap } from '@lucide/vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { reactive, ref } from 'vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { agentSource } from '@/lib/data'
import type { ModelProfile } from '@/lib/types/agent'

defineProps<{ models: ModelProfile[]; canConfigure: boolean }>()

const queryClient = useQueryClient()

/** 每行的编辑草稿：改动在失焦或回车时保存 */
const drafts = reactive<Record<string, string>>({})
/** 每行正在检查连通 */
const checking = ref<string | null>(null)
/** 刚保存过的行，短暂显示“已保存” */
const savedId = ref<string | null>(null)
let savedTimer = 0

const STATUS: Record<ModelProfile['status'], { label: string; tone: string }> = {
  connected: { label: '已连通', tone: 'border-grade-ok-border bg-grade-ok-bg text-grade-ok' },
  unverified: { label: '未探测', tone: 'border-grade-pending-border bg-grade-pending-bg text-grade-pending' },
  failed: { label: '连不上', tone: 'border-grade-high-border bg-grade-high-bg text-grade-high' },
}

function draftOf(model: ModelProfile): string {
  return drafts[model.id] ?? model.model_name
}

const saveMutation = useMutation({
  mutationFn: ({ id, model_name, enabled }: { id: string; model_name: string; enabled: boolean }) =>
    agentSource.updateModel(id, { model_name, enabled }),
  onSuccess: async (_model, vars) => {
    await queryClient.invalidateQueries({ queryKey: ['agent', 'workbench'] })
    if (vars.model_name !== undefined) {
      savedId.value = vars.id
      window.clearTimeout(savedTimer)
      savedTimer = window.setTimeout(() => (savedId.value = null), 1800)
    }
  },
})

/** 改名在失焦或回车时保存；名称没变就不发请求 */
function commitName(model: ModelProfile) {
  const next = (drafts[model.id] ?? '').trim()
  delete drafts[model.id]
  if (!next || next === model.model_name) return
  saveMutation.mutate({ id: model.id, model_name: next, enabled: model.enabled })
}

function toggleEnabled(model: ModelProfile, enabled: boolean) {
  saveMutation.mutate({ id: model.id, model_name: model.model_name, enabled })
}

const checkMutation = useMutation({
  mutationFn: (id: string) => agentSource.checkModel(id),
  onSuccess: async () => {
    await queryClient.invalidateQueries({ queryKey: ['agent', 'workbench'] })
  },
  onSettled: () => {
    checking.value = null
  },
})

function check(model: ModelProfile) {
  if (checking.value) return
  checking.value = model.id
  checkMutation.mutate(model.id)
}

const timeOf = (at: string | null) => (at ? at.replace('T', ' ').slice(0, 16) : '还没查过')
</script>

<template>
  <div class="overflow-x-auto">
    <table class="w-full border-collapse text-left text-sm">
      <thead>
        <tr class="border-b border-border text-xs font-medium text-muted-foreground">
          <th class="min-w-[150px] px-5 py-2.5">分析任务</th>
          <th class="min-w-[180px] px-3 py-2.5">模型名称</th>
          <th class="w-24 px-3 py-2.5">状态</th>
          <th class="w-28 px-3 py-2.5 text-right">响应时间</th>
          <th class="w-36 px-3 py-2.5">上次探测</th>
          <th class="w-16 px-3 py-2.5 text-center">启用</th>
          <th class="w-28 pr-5 py-2.5 text-right">连通</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="model in models" :key="model.id" class="border-b border-border last:border-b-0">
          <td class="px-5 py-2.5 align-middle text-[13px] font-medium text-foreground">{{ model.task }}</td>
          <td class="px-3 py-2.5 align-middle">
            <div class="flex items-center gap-2">
              <Input
                v-if="canConfigure"
                :model-value="draftOf(model)"
                :disabled="saveMutation.isPending.value"
                class="h-8 max-w-[220px] text-[13px]"
                :aria-label="`「${model.task}」用的模型名称`"
                @update:model-value="(value: string | number) => (drafts[model.id] = String(value))"
                @keydown.enter.prevent="commitName(model)"
                @blur="commitName(model)"
              />
              <span v-else class="text-[13px] text-foreground">{{ model.model_name }}</span>
              <span v-if="savedId === model.id" class="inline-flex items-center gap-1 text-xs text-grade-ok">
                <Check :size="13" :stroke-width="1.75" />
                已保存
              </span>
            </div>
          </td>
          <td class="px-3 py-2.5 align-middle">
            <span :class="['inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium', STATUS[model.status].tone]">
              <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
              {{ STATUS[model.status].label }}
            </span>
          </td>
          <td class="num px-3 py-2.5 text-right align-middle text-xs text-foreground">
            {{ model.latency_ms != null ? `${model.latency_ms} ms` : '—' }}
          </td>
          <td class="num px-3 py-2.5 align-middle text-xs text-muted-foreground">{{ timeOf(model.checked_at) }}</td>
          <td class="px-3 py-2.5 text-center align-middle">
            <Switch
              :model-value="model.enabled"
              :disabled="!canConfigure || saveMutation.isPending.value"
              :aria-label="`启停「${model.task}」的模型`"
              @update:model-value="(value: boolean) => toggleEnabled(model, value)"
            />
          </td>
          <td class="py-2.5 pr-5 text-right align-middle">
            <Button
              v-if="canConfigure"
              size="xs"
              variant="outline"
              data-action="check-model"
              :disabled="checking !== null"
              @click="check(model)"
            >
              <LoaderCircle v-if="checking === model.id" :size="12" :stroke-width="1.75" class="animate-spin" />
              <PlugZap v-else :size="12" :stroke-width="1.75" />
              {{ checking === model.id ? '探测中…' : model.status === 'connected' ? '再探一次' : '探测连通' }}
            </Button>
            <span v-else class="text-xs text-muted-foreground">—</span>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="checkMutation.isError.value" class="border-t border-border px-5 py-2.5 text-xs text-grade-high">
      这次连通探测没有成功：改完名称要点“探测连通”才知道模型通不通。请稍后再试一次。
    </p>
    <p v-else-if="saveMutation.isError.value" class="border-t border-border px-5 py-2.5 text-xs text-grade-high">
      刚才的修改没有保存成功，请再试一次。
    </p>
  </div>
</template>
