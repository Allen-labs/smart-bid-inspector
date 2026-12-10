<script setup lang="ts">
/**
 * 招标文件分析里一条线索的详情：特征与等级、原文摘录、事实与推断、修改建议、模型意见与复核。
 * 与标中的线索共用一张线索卡；证据在阅读器里回到招标文件的原文。
 */
import { computed } from 'vue'

import ClueCard from '@/components/analysis/ClueCard.vue'
import GradePill from '@/components/common/GradePill.vue'
import { Button } from '@/components/ui/button'
import Drawer from '@/components/ui/drawer/Drawer.vue'
import { openAssistant } from '@/lib/assistantBridge'
import { traitOfCategory } from '@/lib/traits'
import type { ReviewVerdict, TenderIssue } from '@/lib/types/analysis'

const props = defineProps<{ issue: TenderIssue | null; projectId: string; canReview?: boolean; reviewPending?: boolean }>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ review: [verdict: ReviewVerdict, note: string] }>()

const trait = computed(() => (props.issue ? (traitOfCategory(props.issue.category, 'pre')?.name ?? '') : ''))
const page = computed(() => props.issue?.clue?.evidence.find((item) => item.page_no)?.page_no || props.issue?.page_no || 0)

/** 向智能体提问：带上这一条条款的上下文，面板在右下角打开，抽屉保持不动 */
function askAgent() {
  if (!props.issue) return
  openAssistant({
    projectId: props.projectId,
    context: { kind: 'clue', id: props.issue.id, label: props.issue.title },
    question: '这一条为什么被认为是限制公平竞争的条款？依据哪一条法规，应该怎么改？',
  })
}
</script>

<template>
  <Drawer v-model:open="open" :title="issue?.title ?? ''" :description="issue ? `${trait}${issue.file_name ? ` · ${issue.file_name}` : ''}` : ''" class="max-w-[780px]">
    <div v-if="issue" class="flex flex-col gap-4">
      <div class="flex flex-wrap items-center gap-2">
        <GradePill :grade="issue.grade" />
        <span class="rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{{ trait }}</span>
        <span v-if="page" class="num text-xs text-muted-foreground">招标文件第 {{ page }} 页</span>
        <Button variant="outline" size="xs" class="ml-auto border-gold-border text-gold-strong hover:bg-gold-soft hover:text-gold-strong" @click="askAgent">
          向智能体提问
        </Button>
      </div>

      <ClueCard v-if="issue.clue" :clue="issue.clue" :can-review="canReview" :review-pending="reviewPending" next-label="修改建议" @review="(verdict, note) => emit('review', verdict, note)" />

      <!-- 内置项目的线索没有逐项证据，只有条款与改法 -->
      <div v-else class="flex flex-col gap-4">
        <blockquote class="rounded-sm bg-muted px-3 py-2.5 text-sm leading-[1.7] text-foreground">{{ issue.quote }}</blockquote>
        <dl class="grid gap-3 text-[13px] leading-[1.7] sm:grid-cols-2">
          <div>
            <dt class="text-xs font-medium text-muted-foreground">修改建议</dt>
            <dd class="mt-1 text-foreground">{{ issue.suggestion }}</dd>
          </div>
          <div>
            <dt class="text-xs font-medium text-muted-foreground">法规依据</dt>
            <dd class="mt-1 text-foreground">{{ issue.basis }}</dd>
          </div>
        </dl>
      </div>

      <dl v-if="issue.clue" class="border-t border-border pt-3 text-[13px] leading-[1.7]">
        <dt class="text-xs font-medium text-muted-foreground">法规依据</dt>
        <dd class="mt-1 text-foreground">{{ issue.basis }}</dd>
      </dl>
    </div>
  </Drawer>
</template>
