<script setup lang="ts">
/** 历史运行的关联组只读抽屉：证据直接来自所选快照，绝不重新读取最新结果。 */
import { computed } from 'vue'

import ClueCard from '@/components/analysis/ClueCard.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import Drawer from '@/components/ui/drawer/Drawer.vue'
import { CATEGORIES, REVIEW_LABEL } from '@/lib/grades'
import { shortNames } from '@/lib/names'
import type { RelationGroup } from '@/lib/types/analysis'

const props = defineProps<{
  group: RelationGroup | null
  focusClueId?: string | null
}>()
const open = defineModel<boolean>('open', { required: true })

const shortTitle = computed(() => {
  const group = props.group
  if (!group) return ''
  const names = shortNames(group.bidder_ids.map((id, index) => ({ id, label: group.bidder_names[index] ?? id })))
  return group.bidder_ids.map((id) => names[id]).join(' 与 ')
})
const fullTitle = computed(() => props.group?.bidder_names.join(' 与 ') ?? '')
const grouped = computed(() => {
  const group = props.group
  if (!group) return []
  return CATEGORIES.map(({ key, name }) => ({ key, name, clues: group.clues.filter((clue) => clue.category === key) })).filter(
    (item) => item.clues.length > 0,
  )
})
</script>

<template>
  <Drawer v-model:open="open" :title="shortTitle" :description="fullTitle" class="max-w-[960px]">
    <div v-if="group" class="flex flex-col gap-4">
      <div class="flex flex-wrap items-center gap-2">
        <GradeBadge :grade="group.grade" size="md" />
        <span class="rounded-full border border-border bg-secondary px-2 py-0.5 text-xs font-medium text-muted-foreground">
          {{ REVIEW_LABEL[group.review.verdict] }}
        </span>
        <span class="ml-auto text-xs font-medium text-grade-suspect">历史快照 · 只读</span>
      </div>
      <p class="text-sm leading-[1.75] text-foreground">{{ group.conclusion }}</p>
      <div class="flex flex-col gap-5">
        <section v-for="item in grouped" :key="item.key">
          <h3 class="flex items-center gap-2 text-sm font-semibold text-foreground">
            {{ item.name }}
            <span class="num text-xs font-normal text-muted-foreground">{{ item.clues.length }} 条</span>
          </h3>
          <div class="mt-2 flex flex-col gap-3">
            <ClueCard
              v-for="clue in item.clues"
              :key="clue.id"
              :clue="clue"
              :can-review="false"
              :highlight="focusClueId === clue.id"
            />
          </div>
        </section>
      </div>
    </div>
    <p v-else class="text-sm text-muted-foreground">这次历史运行里没有找到该关联组。</p>
  </Drawer>
</template>
