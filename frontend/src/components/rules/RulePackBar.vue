<script setup lang="ts">
/**
 * 规则包：一条紧凑的筛选带，不是五张大卡片。
 *
 * 规则包是“这次看哪个行业的规则”，属于筛选器，不该占掉半屏。
 * 一行一个包：勾选态、名称、规则条数；点一下筛选，再点取消。
 */
import { Package } from '@lucide/vue'

import type { RulePack } from '@/lib/types/library'

const props = defineProps<{
  packs: RulePack[]
  selectedPack: string
}>()

const emit = defineEmits<{ select: [key: string] }>()

function toggle(key: string) {
  emit('select', props.selectedPack === key ? '' : key)
}
</script>

<template>
  <section class="panel px-4 py-3">
    <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
      <span class="inline-flex items-center gap-1.5 text-[13px] font-semibold text-foreground">
        <Package :size="14" :stroke-width="1.75" class="text-primary" aria-hidden="true" />
        规则包
      </span>
      <span class="text-xs text-muted-foreground">按行业组合启用规则；点一个只看这个包，再点恢复全部</span>
      <div class="ml-auto flex flex-wrap items-center gap-1.5">
        <button
          v-for="pack in packs"
          :key="pack.key"
          type="button"
          class="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[12.5px] transition-colors"
          :class="
            selectedPack === pack.key
              ? 'border-primary bg-primary-soft font-medium text-primary'
              : 'border-border bg-card text-muted-foreground hover:border-line-strong hover:text-foreground'
          "
          :aria-pressed="selectedPack === pack.key"
          :title="`${pack.description || pack.name}（版本 ${pack.version}）`"
          @click="toggle(pack.key)"
        >
          <span>{{ pack.name }}</span>
          <span class="num rounded-full bg-muted px-1.5 text-[12px]">{{ pack.rule_count }}</span>
        </button>
      </div>
    </div>
  </section>
</template>
