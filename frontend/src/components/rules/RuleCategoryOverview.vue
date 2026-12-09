<script setup lang="ts">
/**
 * 九类特征与体检情形的侧栏目录。
 *
 * 不用九宫格：九个大格子占掉整整一屏，读完还是不知道哪类在起作用。
 * 这里用一条竖排列表：每类一行——编号、名称、启用/总数、命中数用一条细横条表示相对量。
 * 命中多的自然长，一眼就能看出哪几类在这个系统里最常触发。
 */
import { computed } from 'vue'

import { CATEGORIES, TENDER_CATEGORIES } from '@/lib/grades'
import type { CategoryStat } from '@/lib/types/library'

const props = defineProps<{
  stats: CategoryStat[]
  selectedCategory: string
}>()

const emit = defineEmits<{ select: [key: string] }>()

const statMap = computed(() => new Map(props.stats.map((item) => [item.key, item])))

const groups = computed(() => {
  return [
    {
      title: '九类围标串标特征',
      note: '投标文件之间比对',
      items: CATEGORIES.map((meta) => {
        const stat = statMap.value.get(meta.key)
        return {
          key: meta.key as string,
          name: meta.name,
          about: meta.about,
          rule_count: stat?.rule_count ?? 0,
          enabled_count: stat?.enabled_count ?? 0,
          hits: stat?.hits_recent ?? 0,
        }
      }),
    },
    {
      title: '招标文件体检情形',
      note: '招标阶段排斥与限制',
      items: TENDER_CATEGORIES.map((meta) => {
        const stat = statMap.value.get(meta.key)
        return {
          key: meta.key as string,
          name: meta.name,
          about: '',
          rule_count: stat?.rule_count ?? 0,
          enabled_count: stat?.enabled_count ?? 0,
          hits: stat?.hits_recent ?? 0,
        }
      }),
    },
  ]
})

/** 条形长度：以全部类别里的最大命中数为基准 */
const maxHits = computed(() => Math.max(1, ...props.stats.map((item) => item.hits_recent)))

function toggle(key: string) {
  emit('select', props.selectedCategory === key ? '' : key)
}
</script>

<template>
  <nav class="space-y-5" aria-label="规则分类">
    <section v-for="group in groups" :key="group.title">
      <div class="flex items-baseline justify-between gap-2 px-1 pb-2">
        <h3 class="text-[13px] font-semibold text-foreground">{{ group.title }}</h3>
        <span class="text-xs text-muted-foreground">{{ group.note }}</span>
      </div>
      <ul class="divide-y divide-border overflow-hidden rounded-md border border-border bg-card">
        <li v-for="item in group.items" :key="item.key">
          <button
            type="button"
            class="flex w-full flex-col gap-1.5 px-3 py-2.5 text-left transition-colors"
            :class="selectedCategory === item.key ? 'bg-primary-soft' : 'hover:bg-muted/60'"
            :aria-pressed="selectedCategory === item.key"
            :title="item.about || item.name"
            @click="toggle(item.key)"
          >
            <span class="flex items-baseline gap-2">
              <span class="num w-9 shrink-0 text-xs text-muted-foreground">{{ item.key }}</span>
              <span
                class="min-w-0 flex-1 truncate text-[13px] font-medium"
                :class="selectedCategory === item.key ? 'text-primary' : 'text-foreground'"
              >{{ item.name }}</span>
              <span class="num shrink-0 text-xs text-foreground-3">{{ item.enabled_count }}/{{ item.rule_count }}</span>
              <span
                class="num w-6 shrink-0 text-right text-[13px] font-semibold"
                :class="item.hits > 0 ? 'text-foreground' : 'text-foreground-3'"
              >{{ item.hits }}</span>
            </span>
            <!-- 相对命中量：一条细横条，满格是全部类别里最多的一类 -->
            <span class="ml-11 flex h-1 items-center" aria-hidden="true">
              <span
                class="h-1 rounded-full transition-[width] duration-300"
                :class="item.hits > 0 ? 'bg-primary' : 'bg-border'"
                :style="{ width: `${Math.max(2, Math.round((item.hits / maxHits) * 100))}%` }"
              />
            </span>
          </button>
        </li>
      </ul>
    </section>
    <p class="px-1 text-xs leading-[1.65] text-muted-foreground">
      每行右侧：启用/总条数 · 近期命中。命中数是最近一次分析里这一类触发了几条线索。
    </p>
  </nav>
</template>
