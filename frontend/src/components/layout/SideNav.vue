<script setup lang="ts">
/** 侧边导航：白色，靠发丝边与画布分开。七项分三组，选中项用主色浅底加主色文字。 */
import { PanelLeftClose, PanelLeftOpen } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import BrandMark from '@/components/brand/BrandMark.vue'
import { useAuth } from '@/composables/useAuth'
import { cn } from '@/lib/utils'
import { NAV_GROUPS } from '@/nav'

const route = useRoute()
const auth = useAuth()

defineProps<{ mobileOpen?: boolean }>()
defineEmits<{ close: [] }>()

// 折叠状态记在本机，下次打开保持
const collapsed = ref(localStorage.getItem('sbi:nav') === 'collapsed')
watch(collapsed, (value) => localStorage.setItem('sbi:nav', value ? 'collapsed' : 'open'))

// 有权限看的项才出现；一组里一项都没有时，整组连同分隔线都不出
const groups = computed(() =>
  NAV_GROUPS.map((group) => group.items.filter((item) => !item.permissions || item.permissions.some((key) => auth.has(key)))).filter(
    (items) => items.length,
  ),
)

function isActive(to: string): boolean {
  if (to === '/') return route.path === '/'
  return route.path === to || route.path.startsWith(`${to}/`)
}
</script>

<template>
  <aside
    :class="
      cn(
        'sticky top-0 z-40 h-screen shrink-0 flex-col border-r border-sidebar-border bg-sidebar',
        collapsed ? 'w-[72px]' : 'w-[236px]',
        mobileOpen ? 'fixed inset-y-0 left-0 flex' : 'hidden lg:flex',
      )
    "
    aria-label="侧边导航"
    data-nav
  >
    <RouterLink
      to="/"
      class="flex h-16 shrink-0 items-center border-b border-sidebar-border px-4"
      aria-label="慧眼识标首页"
      @click="$emit('close')"
    >
      <BrandMark :compact="collapsed" tagline="围标串标风险分析" :size="32" />
    </RouterLink>

    <nav class="flex-1 overflow-y-auto px-3 py-3" aria-label="主导航">
      <template v-for="(items, index) in groups" :key="index">
        <div v-if="index" class="my-2 ml-3 h-px w-6 bg-sidebar-border" aria-hidden="true" />
        <RouterLink
          v-for="item in items"
          :key="item.to"
          :to="item.to"
          :class="cn('nav-item', isActive(item.to) && 'nav-item-active')"
          :title="collapsed ? item.label : undefined"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          @click="$emit('close')"
        >
          <component :is="item.icon" class="shrink-0" :size="18" :stroke-width="1.75" aria-hidden="true" />
          <span v-if="!collapsed" class="truncate">{{ item.label }}</span>
        </RouterLink>
      </template>
    </nav>

    <div class="shrink-0 border-t border-sidebar-border p-3">
      <button
        type="button"
        class="flex h-8 w-full items-center justify-center gap-2 rounded-sm text-xs text-sidebar-foreground transition-colors duration-150 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
        :title="collapsed ? '展开导航' : '收起导航'"
        :aria-label="collapsed ? '展开导航' : '收起导航'"
        @click="collapsed = !collapsed"
      >
        <PanelLeftOpen v-if="collapsed" :size="16" :stroke-width="1.75" aria-hidden="true" />
        <PanelLeftClose v-else :size="16" :stroke-width="1.75" aria-hidden="true" />
        <span v-if="!collapsed">收起导航</span>
      </button>
    </div>
  </aside>
</template>

<style scoped>
.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  height: 40px;
  margin-bottom: 2px;
  padding: 0 12px;
  border-radius: var(--radius-sm);
  font-size: 14px;
  color: var(--sidebar-foreground);
  transition:
    background-color var(--duration-fast) var(--ease-out),
    color var(--duration-fast) var(--ease-out);
}
.nav-item:hover {
  background: var(--muted);
  color: var(--sidebar-accent-foreground);
}
.nav-item-active,
.nav-item-active:hover {
  background: var(--sidebar-accent);
  color: var(--sidebar-primary);
  font-weight: 500;
}
/* 选中项左缘的一道短线：像仪器面板上的指示灯 */
.nav-item-active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 12px;
  width: 3px;
  height: 16px;
  border-radius: 2px;
  background: var(--sidebar-primary);
}
</style>
