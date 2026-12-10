<script setup lang="ts">
/**
 * 二、线索清单：每个关联组一小节——成员、风险等级、复核状态、结论一段，
 * 下面一张表：序号、线索、特征、线索等级、下一步核实什么。
 * 没有关联组时写明原因：暂无法评级与未发现异常的措辞不同。
 */
import { computed } from 'vue'

import GradeBadge from '@/components/common/GradeBadge.vue'
import ReviewPill from '@/components/report/ReviewPill.vue'
import { CATEGORY_NAME } from '@/lib/grades'
import type { ReportIssue, RiskGrade } from '@/lib/types/analysis'

const props = defineProps<{ issues: ReportIssue[]; grade: RiskGrade }>()

const CHINESE_INDEX = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十']

const indexOf = (index: number): string => CHINESE_INDEX[index] ?? String(index + 1)

/** 暂无法评级与未发现异常的空态措辞不同 */
const emptyText = computed(() =>
  props.grade === '暂无法评级'
    ? '投标文件不全，没有可以互相比对的对象，这次暂无法评级。补齐材料重新分析之后，这里会列出线索清单。'
    : '九类特征里已分析的都没有命中，没有形成关联组。',
)

const evidenceOf = (issue: ReportIssue): string => issue.clues.flatMap((clue) => clue.evidence_ids).join('、')
</script>

<template>
  <div>
    <template v-if="issues.length">
      <section v-for="(issue, index) in issues" :key="issue.group_id" :class="['pb-7', index > 0 && 'pt-7 border-t border-border']" class="last:pb-0">
        <div class="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <h3 class="text-[15px] leading-[1.4] font-semibold">关联组{{ indexOf(index) }} · {{ issue.bidders.join(' 与 ') }}</h3>
          <GradeBadge :grade="issue.grade" />
          <ReviewPill :verdict="issue.review_status" />
        </div>
        <p class="measure mt-2.5 text-justify leading-[1.75]">{{ issue.conclusion }}</p>

        <div class="mt-4 overflow-x-auto">
          <table class="report-table w-full min-w-[560px]">
            <thead>
              <tr>
                <th scope="col" class="w-12 text-center">序号</th>
                <th scope="col">线索</th>
                <th scope="col" class="w-28">特征</th>
                <th scope="col" class="w-28 whitespace-nowrap">线索等级</th>
                <th scope="col" class="w-[26%]">下一步核实什么</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(clue, clueIndex) in issue.clues" :key="clue.id">
                <td class="num text-center text-muted-foreground">{{ clueIndex + 1 }}</td>
                <td>
                  <p class="font-medium">{{ clue.title }}</p>
                  <p class="mt-1 text-xs leading-relaxed text-muted-foreground">{{ clue.fact }}</p>
                </td>
                <td>{{ CATEGORY_NAME[clue.category] }}</td>
                <td class="whitespace-nowrap"><GradeBadge :grade="clue.grade" /></td>
                <td class="text-muted-foreground">{{ clue.next_step }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="evidenceOf(issue)" class="mt-2 text-xs text-muted-foreground">证据编号：{{ evidenceOf(issue) }}</p>
      </section>
    </template>
    <p v-else class="text-sm leading-[1.75] text-muted-foreground">{{ emptyText }}</p>
  </div>
</template>
