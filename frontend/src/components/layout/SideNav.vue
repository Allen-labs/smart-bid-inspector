<script setup lang="ts">
/** 侧边导航：墨蓝的机身外框，七项分三组。选中项底色微亮、图标与左缘短线点亮成慧眼金。 */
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
        'sidebar-ink sticky top-0 z-40 h-screen shrink-0 flex-col border-r border-sidebar-border bg-sidebar',
        collapsed ? 'w-[72px]' : 'w-[236px]',
        mobileOpen ? 'fixed inset-y-0 left-0 flex' : 'hidden lg:flex',
      )
    "
    aria-label="侧边导航"
    data-nav
  >
    <RouterLink
      to="/"
      :class="cn('flex h-14 shrink-0 items-center border-b border-sidebar-border', collapsed ? 'justify-center px-0' : 'px-6')"
      aria-label="慧眼识标首页"
      @click="$emit('close')"
    >
      <BrandMark :compact="collapsed" tagline="围标串标风险分析" :size="30" bare on-dark />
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
/* 外框自上而下略深，像一块磨砂的金属面板；不发光、不描边 */
.sidebar-ink {
  background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.045), rgba(255, 255, 255, 0) 34%);
}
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
  background: var(--sidebar-accent);
  color: var(--sidebar-accent-foreground);
}
.nav-item-active,
.nav-item-active:hover {
  background: var(--sidebar-accent);
  color: var(--sidebar-accent-foreground);
  font-weight: 500;
}
/* 选中项：图标点亮成慧眼金，左缘一道短线，像仪器面板上的指示灯 */
.nav-item-active :deep(svg) {
  color: var(--sidebar-primary);
}
.nav-item-active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 12px;
  width: 3px;
  height: 16px;
  border-radius: 2px;
  background: var(--sidebar-primary);
  box-shadow: 0 0 10px rgba(230, 189, 104, 0.5);
}
</style>
