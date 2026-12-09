<script setup lang="ts">
/**
 * 法规、案例、术语三个集合的右侧详情视图，支持与手法库互跳。
 */
import { ArrowUpRight, BookOpen, FileSearch, Scale, Tag } from '@lucide/vue'
import { computed } from 'vue'

import EmptyState from '@/components/common/EmptyState.vue'
import Panel from '@/components/common/Panel.vue'
import type { CaseEntry, Regulation, Technique, Term } from '@/lib/types/knowledge-base'

const props = defineProps<{
  kind: 'regulation' | 'case' | 'term'
  regulation: Regulation | null
  caseEntry: CaseEntry | null
  term: Term | null
  techniques: Technique[]
  terms: Term[]
}>()

const emit = defineEmits<{
  openTechnique: [id: string]
  openTerm: [id: string]
}>()

const APPLIES_LABEL: Record<Regulation['applies_to'], string> = {
  mid: '投标文件分析',
  pre: '招标文件体检',
  both: '投标分析与招标体检通用',
}

const citingTechniques = computed(() => {
  if (!props.regulation) return []
  return props.techniques.filter((t) => t.regulations.some((r) => r.id === props.regulation!.id))
})

const caseTechniques = computed(() => {
  if (!props.caseEntry) return []
  const ids = new Set(props.caseEntry.techniques)
  return props.techniques.filter((t) => ids.has(t.id))
})

const relatedTerms = computed(() => {
  if (!props.term) return []
  const names = new Set(props.term.related)
  return props.terms.filter((t) => names.has(t.id) || names.has(t.name))
})
</script>

<template>
  <Panel class="min-h-[520px]">
    <!-- 法规详情 -->
    <template v-if="kind === 'regulation'">
      <EmptyState
        v-if="!regulation"
        :icon="Scale"
        title="请选择左侧法规条目"
        description="点击左侧法规列表中的任意一条，查看条款要点与关联手法。"
      />
      <article v-else class="space-y-5">
        <header class="border-b border-border pb-4">
          <div class="flex flex-wrap items-center gap-2">
            <span class="rounded-full bg-primary-soft px-2.5 py-0.5 text-xs font-medium text-primary">
              {{ regulation.article }}
            </span>
            <span class="rounded-full bg-muted px-2.5 py-0.5 text-xs text-muted-foreground">
              {{ APPLIES_LABEL[regulation.applies_to] }}
            </span>
          </div>
          <h2 class="mt-2.5 text-lg font-semibold leading-snug text-foreground">
            {{ regulation.title }}
          </h2>
          <p class="mt-2 text-sm leading-relaxed text-muted-foreground">
            {{ regulation.summary }}
          </p>
        </header>

        <section>
          <h3 class="text-sm font-semibold text-foreground">条款要点</h3>
          <ul class="mt-2.5 space-y-2">
            <li
              v-for="(point, idx) in regulation.points"
              :key="idx"
              class="flex items-start gap-2.5 rounded-sm border border-border bg-muted/20 p-3 text-sm leading-relaxed text-foreground"
            >
              <span class="num text-xs font-semibold text-primary">{{ idx + 1 }}.</span>
              <span>{{ point }}</span>
            </li>
          </ul>
        </section>

        <section v-if="citingTechniques.length > 0" class="border-t border-border pt-4">
          <h3 class="text-xs font-semibold text-muted-foreground">引用本条的手法</h3>
          <div class="mt-2 flex flex-wrap gap-2">
            <button
              v-for="tech in citingTechniques"
              :key="tech.id"
              type="button"
              class="inline-flex items-center gap-1 rounded-sm border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:text-primary"
              @click="emit('openTechnique', tech.id)"
            >
              {{ tech.name }}
              <ArrowUpRight class="size-3" :stroke-width="1.75" />
            </button>
          </div>
        </section>
      </article>
    </template>

    <!-- 案例详情 -->
    <template v-else-if="kind === 'case'">
      <EmptyState
        v-if="!caseEntry"
        :icon="FileSearch"
        title="请选择左侧案例条目"
        description="点击左侧典型情形列表中的任意一条，查看经过、发现方式与处理结果。"
      />
      <article v-else class="space-y-5">
        <header class="border-b border-border pb-4">
          <div class="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <span class="num rounded-full bg-muted px-2.5 py-0.5 font-medium text-foreground">
              {{ caseEntry.year }} 年
            </span>
            <span class="rounded-full bg-muted px-2.5 py-0.5">
              {{ caseEntry.industry }}
            </span>
          </div>
          <h2 class="mt-2.5 text-lg font-semibold leading-snug text-foreground">
            {{ caseEntry.title }}
          </h2>
        </header>

        <section>
          <h3 class="text-sm font-semibold text-foreground">事情经过</h3>
          <div class="mt-2.5 space-y-2 text-sm leading-relaxed text-foreground">
            <p v-for="(line, idx) in caseEntry.story" :key="idx">{{ line }}</p>
          </div>
        </section>

        <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
          <section class="rounded-sm border border-border bg-primary-soft/30 p-4">
            <h3 class="text-xs font-semibold text-primary">如何发现</h3>
            <p class="mt-1.5 text-sm leading-relaxed text-foreground">{{ caseEntry.found_by }}</p>
          </section>
          <section class="rounded-sm border border-border bg-muted/30 p-4">
            <h3 class="text-xs font-semibold text-muted-foreground">处理结果</h3>
            <p class="mt-1.5 text-sm leading-relaxed text-foreground">{{ caseEntry.outcome }}</p>
          </section>
        </div>

        <section v-if="caseTechniques.length > 0" class="border-t border-border pt-4">
          <h3 class="text-xs font-semibold text-muted-foreground">涉及手法</h3>
          <div class="mt-2 flex flex-wrap gap-2">
            <button
              v-for="tech in caseTechniques"
              :key="tech.id"
              type="button"
              class="inline-flex items-center gap-1 rounded-sm border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:text-primary"
              @click="emit('openTechnique', tech.id)"
            >
              {{ tech.name }}
              <ArrowUpRight class="size-3" :stroke-width="1.75" />
            </button>
          </div>
        </section>
      </article>
    </template>

    <!-- 术语详情 -->
    <template v-else>
      <EmptyState
        v-if="!term"
        :icon="BookOpen"
        title="请选择左侧术语"
        description="点击左侧术语列表中的任意词条，查看统一定义与关联术语。"
      />
      <article v-else class="space-y-5">
        <header class="border-b border-border pb-4">
          <div class="flex items-center gap-2">
            <Tag class="size-4 text-primary" :stroke-width="1.75" />
            <h2 class="text-lg font-semibold leading-snug text-foreground">
              {{ term.name }}
            </h2>
          </div>
        </header>

        <section>
          <h3 class="text-xs font-semibold text-muted-foreground">术语释义</h3>
          <p class="mt-2 text-sm leading-relaxed text-foreground">
            {{ term.definition }}
          </p>
        </section>

        <section v-if="relatedTerms.length > 0" class="border-t border-border pt-4">
          <h3 class="text-xs font-semibold text-muted-foreground">相关术语</h3>
          <div class="mt-2 flex flex-wrap gap-2">
            <button
              v-for="rel in relatedTerms"
              :key="rel.id"
              type="button"
              class="inline-flex items-center gap-1 rounded-full border border-border bg-muted/40 px-3 py-1 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:text-primary"
              @click="emit('openTerm', rel.id)"
            >
              {{ rel.name }}
            </button>
          </div>
        </section>
      </article>
    </template>
  </Panel>
</template>
