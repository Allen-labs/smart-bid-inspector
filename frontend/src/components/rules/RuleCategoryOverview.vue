<script setup lang="ts">
/**
 * 规则分类的侧栏目录：招标文件规则、投标文件规则各一段，每段里按类别一行。
 * 一行：类别名、条数、停用数；点一下只看这一类，再点恢复全部。
 */
export interface CategoryGroupItem {
  category: string
  name: string
  /** 这一类的规则条数 */
  total: number
  /** 其中停用的条数 */
  disabled: number
}

export interface CategoryGroup {
  key: string
  title: string
  items: CategoryGroupItem[]
}

defineProps<{
  groups: CategoryGroup[]
  selectedCategory: string
}>()

const emit = defineEmits<{ select: [key: string] }>()

function toggle(key: string) {
  emit('select', key)
}
</script>

<template>
  <nav class="space-y-5" aria-label="规则分类">
    <section v-for="group in groups" :key="group.key">
      <div class="flex items-baseline justify-between gap-2 px-1 pb-2">
        <h3 class="text-[13px] font-semibold text-foreground">{{ group.title }}</h3>
        <span class="num text-xs text-muted-foreground">{{ group.items.reduce((sum, item) => sum + item.total, 0) }} 条</span>
      </div>
      <ul class="divide-y divide-border overflow-hidden rounded-md border border-border bg-card">
        <li v-for="item in group.items" :key="item.category">
          <button
            type="button"
            class="flex w-full items-center gap-2 px-3 py-2.5 text-left transition-colors"
            :class="selectedCategory === item.category ? 'bg-primary-soft' : 'hover:bg-muted/60'"
            :aria-pressed="selectedCategory === item.category"
            @click="toggle(item.category)"
          >
            <span
              class="min-w-0 flex-1 truncate text-[13px] font-medium"
              :class="selectedCategory === item.category ? 'text-primary' : 'text-foreground'"
            >{{ item.name }}</span>
            <span class="num shrink-0 text-xs text-foreground-3">{{ item.total }}</span>
            <span v-if="item.disabled > 0" class="num w-9 shrink-0 text-right text-xs text-grade-suspect" title="这一类里有停用的规则">
              停 {{ item.disabled }}
            </span>
            <span v-else class="w-9 shrink-0" aria-hidden="true" />
          </button>
        </li>
      </ul>
    </section>
    <p class="px-1 text-xs leading-[1.65] text-muted-foreground">
      每行右侧：条数 · 停用数。停用的规则在下一次分析里不再出这类线索。
    </p>
  </nav>
</template>
