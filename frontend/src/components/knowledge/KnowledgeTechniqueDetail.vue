<script setup lang="ts">
/**
 * 手法详情面板：固定六块结构（识别信号、需要的数据、排除项、法规依据、典型情形、发现后先核实什么）。
 * 顶部放对应九类特征与对应规则编号（点击跳转规则库）。不出现正则或内部技术路径。
 */
import {
  AlertCircle,
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  Database,
  FileSearch,
  Scale,
  ShieldOff,
} from '@lucide/vue'
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import EmptyState from '@/components/common/EmptyState.vue'
import Panel from '@/components/common/Panel.vue'
import { CATEGORY_NAME } from '@/lib/grades'
import type { CaseEntry, Regulation, Technique } from '@/lib/types/knowledge-base'

const props = defineProps<{
  technique: Technique | null
  regulations: Regulation[]
  cases: CaseEntry[]
}>()

const emit = defineEmits<{
  openRegulation: [id: string]
  openCase: [id: string]
}>()

const router = useRouter()

const regMap = computed(() => new Map(props.regulations.map((r) => [r.id, r])))
const caseMap = computed(() => new Map(props.cases.map((c) => [c.id, c])))

const linkedRegulations = computed(() =>
  (props.technique?.regulations ?? []).map((ref) => ({
    id: ref.id,
    note: ref.note,
    reg: regMap.value.get(ref.id) ?? null,
  })),
)

const linkedCases = computed(() =>
  (props.technique?.cases ?? [])
    .map((id) => caseMap.value.get(id))
    .filter((item): item is CaseEntry => Boolean(item)),
)

function goRulesByCategory(cat: string) {
  void router.push({ path: '/rules', query: { category: cat } })
}

function goRulesByRuleId(ruleId: string) {
  void router.push({ path: '/rules', query: { q: ruleId } })
}
</script>

<template>
  <Panel class="min-h-[560px]">
    <EmptyState
      v-if="!technique"
      :icon="BookOpen"
      title="请选择左侧手法查看详情"
      description="点击左侧手法目录中的任意条目，即可查看识别信号、需要的数据、排除项与法规依据。"
    />

    <article v-else class="space-y-6">
      <!-- 顶部：手法名称、别名、一句话说明 + 对应九类特征 & 对应规则 -->
      <header class="border-b border-border pb-4">
        <div class="flex flex-wrap items-baseline gap-2.5">
          <h2 class="text-[20px] leading-snug font-semibold tracking-tight text-foreground">
            {{ technique.name }}
          </h2>
          <span v-if="technique.aliases.length > 0" class="text-xs text-muted-foreground">
            又称：{{ technique.aliases.join('、') }}
          </span>
        </div>

        <p class="mt-2 text-sm leading-relaxed text-muted-foreground">
          {{ technique.summary }}
        </p>

        <div class="mt-3.5 flex flex-wrap items-center gap-2">
          <button
            v-for="cat in technique.categories"
            :key="cat"
            type="button"
            class="inline-flex items-center gap-1 rounded-full border border-primary/25 bg-primary-soft px-2.5 py-0.5 text-xs font-medium text-primary transition-colors hover:bg-primary/15"
            @click="goRulesByCategory(cat)"
          >
            <span>{{ CATEGORY_NAME[cat] ?? cat }}</span>
            <ArrowUpRight class="size-3" :stroke-width="1.75" />
          </button>

          <span v-if="technique.rules.length > 0" class="ml-1 text-xs text-muted-foreground">
            对应规则：
          </span>
          <button
            v-for="ruleId in technique.rules"
            :key="ruleId"
            type="button"
            class="num inline-flex items-center gap-0.5 rounded-sm border border-border bg-muted/60 px-2 py-0.5 text-xs font-medium tracking-[0.04em] text-foreground transition-colors hover:border-primary/40 hover:text-primary"
            @click="goRulesByRuleId(ruleId)"
          >
            {{ ruleId }}
            <ArrowUpRight class="size-3 text-muted-foreground" :stroke-width="1.75" />
          </button>
        </div>
      </header>

      <!-- 1. 识别信号 -->
      <section class="rounded-sm border border-primary/20 bg-primary-soft/30 p-4">
        <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-foreground">
          <AlertCircle class="size-4 text-primary" :stroke-width="1.75" />
          识别信号
        </h3>
        <ul class="mt-2.5 space-y-2">
          <li
            v-for="(signal, idx) in technique.signals"
            :key="idx"
            class="flex items-start gap-2 text-sm leading-relaxed text-foreground"
          >
            <span class="mt-2 size-1.5 shrink-0 rounded-full bg-primary" aria-hidden="true" />
            <span>{{ signal }}</span>
          </li>
        </ul>
      </section>

      <!-- 2. 需要的数据 & 3. 排除项 -->
      <div class="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <section class="rounded-sm border border-border bg-card p-4">
          <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-foreground">
            <Database class="size-4 text-primary" :stroke-width="1.75" />
            需要的数据
          </h3>
          <ul class="mt-2.5 space-y-2.5">
            <li
              v-for="(need, idx) in technique.needs"
              :key="idx"
              class="text-sm leading-relaxed text-foreground"
            >
              <span class="font-medium text-foreground">{{ need.label }}：</span>
              <span class="text-muted-foreground">{{ need.detail }}</span>
            </li>
          </ul>
        </section>

        <section class="rounded-sm border border-border bg-muted/40 p-4">
          <div class="flex items-baseline justify-between gap-2">
            <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-foreground">
              <ShieldOff class="size-4 text-muted-foreground" :stroke-width="1.75" />
              排除项
            </h3>
            <span class="text-xs text-muted-foreground">这些情况不算</span>
          </div>
          <ul class="mt-2.5 space-y-2">
            <li
              v-for="(item, idx) in technique.exclusions"
              :key="idx"
              class="flex items-start gap-2 text-sm leading-relaxed text-muted-foreground"
            >
              <span class="mt-2 size-1.5 shrink-0 rounded-full bg-muted-foreground/60" aria-hidden="true" />
              <span>{{ item }}</span>
            </li>
          </ul>
        </section>
      </div>

      <!-- 4. 法规依据 & 5. 典型情形 -->
      <div class="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <section class="rounded-sm border border-border bg-card p-4">
          <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-foreground">
            <Scale class="size-4 text-primary" :stroke-width="1.75" />
            法规依据
          </h3>
          <div v-if="linkedRegulations.length === 0" class="mt-2.5 text-xs text-muted-foreground">
            暂无关联法规条目。
          </div>
          <ul v-else class="mt-2.5 space-y-2">
            <li v-for="item in linkedRegulations" :key="item.id">
              <button
                type="button"
                class="group w-full rounded-sm border border-border bg-muted/20 p-3 text-left transition-colors hover:border-primary/40 hover:bg-primary-soft/30"
                @click="emit('openRegulation', item.id)"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="text-xs font-semibold text-foreground group-hover:text-primary">
                    {{ item.reg ? `${item.reg.title} ${item.reg.article}` : item.id }}
                  </span>
                  <ArrowUpRight class="size-3.5 shrink-0 text-muted-foreground group-hover:text-primary" :stroke-width="1.75" />
                </div>
                <p v-if="item.note" class="mt-1 text-xs leading-relaxed text-muted-foreground">
                  {{ item.note }}
                </p>
              </button>
            </li>
          </ul>
        </section>

        <section class="rounded-sm border border-border bg-card p-4">
          <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-foreground">
            <FileSearch class="size-4 text-primary" :stroke-width="1.75" />
            典型情形
          </h3>
          <div v-if="linkedCases.length === 0" class="mt-2.5 text-xs text-muted-foreground">
            暂无关联案例条目。
          </div>
          <ul v-else class="mt-2.5 space-y-2">
            <li v-for="entry in linkedCases" :key="entry.id">
              <button
                type="button"
                class="group w-full rounded-sm border border-border bg-muted/20 p-3 text-left transition-colors hover:border-primary/40 hover:bg-primary-soft/30"
                @click="emit('openCase', entry.id)"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="text-xs font-semibold text-foreground group-hover:text-primary">
                    {{ entry.title }}
                  </span>
                  <ArrowUpRight class="size-3.5 shrink-0 text-muted-foreground group-hover:text-primary" :stroke-width="1.75" />
                </div>
                <div class="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
                  <span class="num">{{ entry.year }} 年</span>
                  <span>·</span>
                  <span>{{ entry.industry }}</span>
                </div>
              </button>
            </li>
          </ul>
        </section>
      </div>

      <!-- 6. 发现后先核实什么 -->
      <section class="rounded-sm border border-border bg-card p-4">
        <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-foreground">
          <CheckCircle2 class="size-4 text-primary" :stroke-width="1.75" />
          发现后先核实什么
        </h3>
        <ol class="mt-2.5 space-y-2">
          <li
            v-for="(step, idx) in technique.next_steps"
            :key="idx"
            class="flex items-start gap-2.5 text-sm leading-relaxed text-foreground"
          >
            <span class="num mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold text-foreground">
              {{ idx + 1 }}
            </span>
            <span>{{ step }}</span>
          </li>
        </ol>
      </section>
    </article>
  </Panel>
</template>
