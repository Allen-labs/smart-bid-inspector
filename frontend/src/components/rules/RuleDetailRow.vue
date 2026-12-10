<script setup lang="ts">
/**
 * 规则行内展开明细：依据全文、判定信号、使用边界、依赖的数据、生效期限与模型复核。
 * 招标文件规则的判定信号是正则：白话说明放在正文，正则原文收进「技术细节」折叠区。
 */
import { ChevronDown, Scale, Sparkles } from '@lucide/vue'
import { computed, ref } from 'vue'

import type { Rule } from '@/lib/types/library'

import { sanitizeRuleText, STRENGTH_LABEL } from './ruleLabels'

const props = defineProps<{ rule: Rule }>()

/** 技术细节折叠区：默认收起，看得懂白话的人不需要打开 */
const techOpen = ref(false)

const basisText = computed(() => props.rule.basis) // 依据里是法规的正式名称，不替换用词

const signalIntro = computed(() =>
  props.rule.patterns.length
    ? '分析招标文件时，在正文里逐句匹配一组文字特征（原文见下方「技术细节」），命中任意一条就记一条线索。'
    : '分析投标文件时由引擎按文档属性、联系方式、报价等结构化字段逐项比对，命中就记一条线索；比对式由引擎内置，不在这里展示。',
)

const effectText = computed(() => {
  const parts: string[] = []
  if (props.rule.effective_from) parts.push(`自 ${props.rule.effective_from.slice(0, 10)} 起生效`)
  if (props.rule.effective_to) parts.push(`至 ${props.rule.effective_to.slice(0, 10)} 失效`)
  if (!parts.length) return '长期有效'
  return parts.join('，')
})
</script>

<template>
  <tr class="bg-muted/30">
    <td colspan="8" class="border-b border-border px-5 py-4">
      <div class="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <!-- 左栏：依据与判定信号 -->
        <div class="space-y-4">
          <div>
            <h4 class="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
              <Scale class="size-3.5" :stroke-width="1.75" />
              依据
            </h4>
            <p class="mt-1.5 text-[13px] leading-[1.7] text-foreground">{{ basisText || '领域包没有标注法规依据' }}</p>
            <!-- 依据里点名了已失效或待核对的文件：明说，别让复核人员以为它是现行依据 -->
            <p
              v-if="/有效期|届满|已废止|待核对/.test(basisText)"
              class="mt-1.5 rounded-sm border border-grade-suspect-border bg-grade-suspect-bg px-2 py-1.5 text-xs leading-[1.6] text-grade-suspect"
            >
              依据里有已失效或待核对的文件：引用它只为说明问题类型，判断时以现行法规为准。
            </p>
          </div>

          <div>
            <h4 class="text-xs font-semibold text-muted-foreground">判定信号</h4>
            <p class="mt-1.5 text-[13px] leading-[1.7] text-foreground">{{ signalIntro }}</p>

            <!-- 技术细节：正则原文收进折叠区，配一句白话说明 -->
            <div v-if="rule.patterns.length" class="mt-2.5">
              <button
                type="button"
                class="inline-flex items-center gap-1 text-xs text-muted-foreground transition-colors hover:text-foreground"
                :aria-expanded="techOpen"
                @click="techOpen = !techOpen"
              >
                <ChevronDown class="size-3.5 transition-transform" :class="techOpen ? 'rotate-180' : ''" :stroke-width="1.75" />
                技术细节（{{ rule.patterns.length }} 组匹配式原文）
              </button>
              <div v-if="techOpen" class="mt-2 space-y-1.5">
                <p class="text-xs leading-[1.6] text-muted-foreground">
                  下面的匹配式按正则表达式语法写在领域包里，供技术人员排查误匹配时对照。
                </p>
                <p
                  v-for="(pattern, index) in rule.patterns"
                  :key="index"
                  class="num rounded-sm border border-border bg-card px-2.5 py-1.5 text-xs leading-[1.6] break-all text-muted-foreground"
                >
                  {{ pattern }}
                </p>
              </div>
            </div>
          </div>
        </div>

        <!-- 右栏：状态标签、使用边界、依赖的数据、期限 -->
        <div class="space-y-4">
          <div class="flex flex-wrap gap-2">
            <span class="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground">
              强度：
              <strong class="font-medium text-foreground">{{ STRENGTH_LABEL[rule.strength] }}</strong>
            </span>
            <span
              v-if="rule.statutory"
              class="inline-flex items-center gap-1 rounded-full border border-grade-high-border bg-grade-high-bg px-2.5 py-1 text-xs font-medium text-grade-high"
            >
              法定「视为串通」情形
            </span>
            <span class="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground">
              <Sparkles class="size-3.5 text-primary" :stroke-width="1.75" />
              命中后{{ rule.model_review ? '送模型排除公共素材' : '不送模型，直接计线索' }}
            </span>
          </div>

          <div>
            <h4 class="text-xs font-semibold text-muted-foreground">使用边界</h4>
            <p class="mt-1.5 text-[13px] leading-[1.7] text-foreground">{{ sanitizeRuleText(rule.note) || '领域包没有写这条规则的使用边界。' }}</p>
          </div>

          <div>
            <h4 class="text-xs font-semibold text-muted-foreground">依赖的数据</h4>
            <p class="mt-1.5 text-[13px] leading-[1.7] text-foreground">{{ sanitizeRuleText(rule.needs) || '本系统手里的材料即可判定，不额外依赖资料。' }}</p>
          </div>

          <div class="flex flex-wrap items-center gap-x-6 gap-y-1 text-xs text-muted-foreground">
            <span>{{ effectText }}</span>
            <span class="num">近期命中 {{ rule.hits }} 条</span>
          </div>
        </div>
      </div>
    </td>
  </tr>
</template>
