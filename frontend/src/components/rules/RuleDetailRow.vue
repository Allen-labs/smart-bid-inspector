<script setup lang="ts">
/**
 * 规则行内展开明细：判断逻辑、依据法规、模型排除公共素材、阈值调节（滑块 + 数字输入 + 说明）。
 * 展开处即编辑处，不另开对话框。
 */
import { Lock, RotateCcw, Save, Scale, SlidersHorizontal, Sparkles } from '@lucide/vue'
import { computed, reactive, watch } from 'vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { Rule } from '@/lib/types/library'

import { sanitizeRuleText } from './ruleLabels'

const props = defineProps<{
  rule: Rule
  canMaintain: boolean
  saving: boolean
}>()

const emit = defineEmits<{
  saveThresholds: [ruleId: string, thresholds: Record<string, number>]
}>()

const draft = reactive<Record<string, number>>({})

function syncDraft() {
  for (const key of Object.keys(draft)) delete draft[key]
  for (const t of props.rule.thresholds) {
    draft[t.key] = t.value
  }
}

watch(() => props.rule.thresholds, syncDraft, { immediate: true, deep: true })

const isDirty = computed(() =>
  props.rule.thresholds.some((t) => draft[t.key] !== undefined && Number(draft[t.key]) !== t.value),
)

function onNumberInput(key: string, min: number, max: number, raw: string | number) {
  const num = Number(raw)
  if (!Number.isFinite(num)) return
  draft[key] = Math.min(max, Math.max(min, num))
}

function submit() {
  if (!props.canMaintain || !isDirty.value) return
  const payload: Record<string, number> = {}
  for (const t of props.rule.thresholds) {
    const val = draft[t.key]
    if (val !== undefined && Number(val) !== t.value) {
      payload[t.key] = Number(val)
    }
  }
  if (Object.keys(payload).length > 0) {
    emit('saveThresholds', props.rule.id, payload)
  }
}
</script>

<template>
  <tr class="bg-muted/30">
    <td colspan="10" class="border-b border-border px-5 py-4">
      <div class="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <!-- 左栏：判断逻辑、法规依据、模型复核 -->
        <div class="space-y-4 lg:col-span-6">
          <div>
            <h4 class="text-xs font-semibold text-muted-foreground">判断逻辑</h4>
            <p class="mt-1.5 text-sm leading-relaxed text-foreground">
              {{ sanitizeRuleText(rule.logic) }}
            </p>
          </div>

          <div v-if="rule.basis.length > 0">
            <h4 class="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
              <Scale class="size-3.5" :stroke-width="1.75" />
              依据法规
            </h4>
            <ul class="mt-1.5 space-y-1">
              <li
                v-for="(item, index) in rule.basis"
                :key="index"
                class="text-xs leading-relaxed text-foreground"
              >
                {{ item }}
              </li>
            </ul>
          </div>

          <div class="flex flex-wrap items-center gap-4 border-t border-border pt-3 text-xs">
            <span class="inline-flex items-center gap-1.5 text-muted-foreground">
              <Sparkles class="size-3.5 text-primary" :stroke-width="1.75" />
              命中后送模型排除公共素材：
              <strong class="font-medium text-foreground">{{ rule.model_review ? '是' : '否' }}</strong>
            </span>
          </div>
        </div>

        <!-- 右栏：阈值调节 -->
        <div class="lg:col-span-6">
          <div class="flex items-center justify-between gap-2">
            <h4 class="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
              <SlidersHorizontal class="size-3.5" :stroke-width="1.75" />
              阈值设置
            </h4>
            <span v-if="!canMaintain" class="inline-flex items-center gap-1 text-xs text-muted-foreground">
              <Lock class="size-3" :stroke-width="1.75" />
              只有规则维护人员可以修改
            </span>
          </div>

          <div v-if="rule.thresholds.length === 0" class="mt-2 rounded-sm border border-border bg-card px-3.5 py-3 text-xs text-muted-foreground">
            该规则采用固定条件触发，无可调数值阈值。
          </div>

          <div v-else class="mt-2 space-y-3">
            <div
              v-for="t in rule.thresholds"
              :key="t.key"
              class="rounded-sm border border-border bg-card p-3"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <label :for="`thr-${rule.id}-${t.key}`" class="text-xs font-medium text-foreground">
                  {{ t.label }}
                </label>
                <div class="flex items-center gap-1.5">
                  <Input
                    :id="`thr-${rule.id}-${t.key}`"
                    type="number"
                    class="num h-7 w-24 text-right text-xs"
                    :min="t.min"
                    :max="t.max"
                    :step="t.step"
                    :model-value="draft[t.key]"
                    :disabled="!canMaintain || saving"
                    @update:model-value="(val) => onNumberInput(t.key, t.min, t.max, val)"
                  />
                  <span class="text-xs text-muted-foreground">{{ t.unit }}</span>
                </div>
              </div>

              <div class="mt-2.5 flex items-center gap-3">
                <span class="num text-[12px] text-muted-foreground">{{ t.min }}</span>
                <input
                  type="range"
                  class="h-1.5 flex-1 cursor-pointer accent-primary disabled:cursor-not-allowed disabled:opacity-50"
                  :min="t.min"
                  :max="t.max"
                  :step="t.step"
                  :value="draft[t.key]"
                  :disabled="!canMaintain || saving"
                  :aria-label="t.label"
                  @input="onNumberInput(t.key, t.min, t.max, ($event.target as HTMLInputElement).value)"
                />
                <span class="num text-[12px] text-muted-foreground">{{ t.max }}</span>
              </div>

              <p class="mt-2 text-xs leading-relaxed text-muted-foreground">
                {{ t.hint }}
              </p>
            </div>

            <div v-if="canMaintain" class="flex items-center justify-end gap-2 pt-1">
              <Button
                v-if="isDirty"
                size="sm"
                variant="outline"
                :disabled="saving"
                @click="syncDraft"
              >
                <RotateCcw class="size-3.5" :stroke-width="1.75" />
                还原
              </Button>
              <Button
                size="sm"
                :disabled="!isDirty || saving"
                data-test="save-threshold-btn"
                @click="submit"
              >
                <Save class="size-3.5" :stroke-width="1.75" />
                {{ saving ? '保存中…' : '保存阈值' }}
              </Button>
            </div>
          </div>
        </div>
      </div>
    </td>
  </tr>
</template>
