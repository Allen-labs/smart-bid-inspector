<script setup lang="ts">
/**
 * 结论卡：分析页的第一屏，只回答三个问题——结论是什么、凭什么定级、涉及多少。
 * 左边是结论等级，中间是一句话结论与定级依据，右边是几个关键数字。
 * 特征命中、线索清单与智能研判的细节在下面的区块里，不挤在第一屏。
 */
import { CircleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import BrandMark from '@/components/brand/BrandMark.vue'
import GradeRing from '@/components/viz/GradeRing.vue'
import { Button } from '@/components/ui/button'
import type { AnalysisScope, ProjectJudgement, RiskGrade, TenderGrade } from '@/lib/types/analysis'

const props = defineProps<{
  grade: RiskGrade | TenderGrade | null
  /** 环里的小字：项目风险等级 / 分析结论 */
  caption: string
  headline: string
  /** 引擎给出的定级依据 */
  basis: string
  stats: Array<{ label: string; value: number | string }>
  synthesis?: ProjectJudgement | null
  /** 这一次分析覆盖了多大范围；preliminary 表示有特征因缺资料没核 */
  scope?: AnalysisScope | null
  /** 导出报告的站内地址；给了就用链接 */
  reportTo?: string
  /** 直接下载报告：给了按钮文字就显示按钮，点击交给上一级处理 */
  exportLabel?: string
}>()

const emit = defineEmits<{ ask: []; trace: []; export: [] }>()

/** 卡片里的定级依据去掉括号里的投标人名单：名单在线索清单里逐条都有，放在这里只会把一句话撑成三行 */
const briefBasis = computed(() => props.basis.replace(/（[^（）]*）/g, '').replace(/^已查/, '已查'))

const judged = computed(() => Boolean(props.synthesis?.available))
const seconds = computed(() => {
  const ms = props.synthesis?.latency_ms ?? 0
  return ms ? `${(ms / 1000).toFixed(1)} 秒` : ''
})
</script>

<template>
  <section class="conclusion relative overflow-hidden rounded-md border border-border bg-card shadow-card" data-conclusion-card>
    <!-- 顶上一道慧眼金细线：这一块的结论出自智能体 -->
    <span class="gold-thread" aria-hidden="true" />

    <div class="flex flex-col gap-x-8 gap-y-5 px-6 py-5 lg:flex-row lg:items-center">
      <!-- 等级盘：环里只放等级名；说明写在环下方，环内不塞两行字，任何档位都不会压到描边 -->
      <div class="flex shrink-0 flex-col items-center gap-2">
        <GradeRing :grade="grade" :size="132" />
        <p class="text-xs text-muted-foreground">{{ caption }}</p>
      </div>

      <div class="min-w-0 flex-1">
        <h2 class="text-pretty text-[20px] leading-[1.5] font-semibold tracking-[-0.005em] text-foreground">{{ headline }}</h2>
        <p v-if="basis" class="mt-2 text-[13px] leading-6 text-muted-foreground" :title="basis">
          <span class="font-medium text-foreground">定级依据：</span>{{ briefBasis }}
        </p>

        <!-- 分析范围：只传了投标文件也能出初步结论，但要标出来，别让人把“没查”读成“没问题” -->
        <p
          v-if="scope && scope.level === 'preliminary'"
          class="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-sm border border-grade-watch-border bg-grade-watch-bg px-2.5 py-1.5 text-xs leading-5 text-grade-watch"
        >
          <CircleAlert :size="13" :stroke-width="1.75" class="shrink-0" aria-hidden="true" />
          <span class="font-medium">初步分析</span>
          <span class="text-foreground">
            已核 <span class="num">{{ scope.analysed }}</span>/<span class="num">{{ scope.total }}</span> 项
            <template v-if="scope.missing_names.length">，{{ scope.missing_names.join('、') }}因缺资料未分析</template>
          </span>
        </p>

        <!-- 智能体参与了哪一步：有项目级结论就写明几条推理、耗时；没有就如实说明 -->
        <p v-if="synthesis" class="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs leading-5 text-muted-foreground">
          <BrandMark :size="18" compact bare :animate="judged ? 'working' : 'never'" />
          <template v-if="judged">
            <span class="font-medium text-foreground">项目级智能研判</span>
            <span aria-hidden="true">·</span>
            <span><span class="num">{{ synthesis.points.length }}</span> 条推理均标注依据</span>
            <template v-if="seconds"><span aria-hidden="true">·</span><span class="num">{{ seconds }}</span></template>
          </template>
          <template v-else>本次未生成项目级智能研判，结论按规则比对结果给出</template>
        </p>
      </div>

      <dl class="grid shrink-0 grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4 lg:flex lg:gap-8">
        <div v-for="stat in stats" :key="stat.label" class="flex min-w-[64px] flex-col gap-1">
          <dt class="text-xs text-muted-foreground">{{ stat.label }}</dt>
          <dd class="num text-[24px] leading-none font-semibold tracking-tight text-foreground">{{ stat.value }}</dd>
        </div>
      </dl>
    </div>

    <footer class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border px-6 py-2">
      <p class="text-xs leading-5 text-muted-foreground">线索不是认定结论；确认、排除与待核的复核结果写入风险分析报告。</p>
      <div class="flex flex-wrap items-center gap-1">
        <Button variant="ghost" size="xs" class="text-muted-foreground" @click="emit('trace')">分析过程</Button>
        <Button
          variant="outline"
          size="xs"
          class="border-gold-border text-gold-strong hover:bg-gold-soft hover:text-gold-strong"
          @click="emit('ask')"
        >
          向智能体提问
        </Button>
        <Button v-if="reportTo" variant="ghost" size="xs" as-child>
          <RouterLink :to="reportTo">导出报告</RouterLink>
        </Button>
        <Button v-if="exportLabel" variant="ghost" size="xs" @click="emit('export')">{{ exportLabel }}</Button>
      </div>
    </footer>
  </section>
</template>

<style scoped>
.conclusion {
  box-shadow: 0 1px 2px rgb(18 34 74 / 0.04), 0 8px 24px -18px rgb(138 90 12 / 0.35);
}
/* 顶上的慧眼金细线：从两侧淡入，中间最亮 */
.gold-thread {
  position: absolute;
  inset-inline: 0;
  top: 0;
  height: 2px;
  background: linear-gradient(90deg, transparent, var(--gold-bright) 16%, var(--gold) 50%, var(--gold-bright) 84%, transparent);
  opacity: 0.9;
}
</style>
