<script setup lang="ts">
/**
 * 配置：人员、通知、审计与系统怎么管。
 * 五个分区用一排页签切换，地址是路径：分组与权限、通知、会话管理、审计记录、系统状态。
 * 没有对应权限的人看不到那个页签；系统状态登录即可看。
 * 页签用链接实现：地址就是事实来源，刷新、分享、前进后退都落回同一个分区。
 */
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAuth } from '@/composables/useAuth'
import AppShell from '@/layouts/AppShell.vue'
import { cn } from '@/lib/utils'
import AuditSection from './AuditSection.vue'
import GroupsSection from './GroupsSection.vue'
import NotificationsSection from './NotificationsSection.vue'
import SessionsSection from './SessionsSection.vue'
import SystemSection from './SystemSection.vue'

const route = useRoute()
const router = useRouter()
const auth = useAuth()

const SECTIONS = [
  { key: 'groups', label: '分组与权限', permission: 'user.manage', component: GroupsSection },
  { key: 'notifications', label: '通知', permission: 'notification.configure', component: NotificationsSection },
  { key: 'sessions', label: '会话管理', permission: '', component: SessionsSection },
  { key: 'audit', label: '审计记录', permission: 'audit.view', component: AuditSection },
  { key: 'system', label: '系统状态', permission: '', component: SystemSection },
] as const

type SectionKey = (typeof SECTIONS)[number]['key']

const allowed = computed(() => SECTIONS.filter((section) => auth.has(section.permission)))

const activeKey = computed<SectionKey | null>(() => {
  const raw = String(route.params.section ?? '')
  return allowed.value.find((section) => section.key === raw)?.key ?? null
})

const current = computed(() => activeKey.value ?? allowed.value[0]?.key ?? null)
const section = computed(() => allowed.value.find((item) => item.key === current.value))

// 地址指向不存在的分区、或这个人没有那个分区的权限：换到第一个有权限的分区
if (!activeKey.value && allowed.value[0]) {
  void router.replace(`/settings/${allowed.value[0].key}`)
}
</script>

<template>
  <AppShell>
    <div class="space-y-5">
      <header class="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 class="text-[26px] leading-tight font-semibold tracking-tight text-foreground">配置</h1>
          <p class="mt-1 text-[13px] text-muted-foreground">分组与权限、通知、审计与系统状态</p>
        </div>
      </header>

      <nav class="-mb-px flex gap-1 border-b border-border" aria-label="配置分区">
        <RouterLink
          v-for="item in allowed"
          :key="item.key"
          :to="`/settings/${item.key}`"
          :class="
            cn(
              'relative px-3.5 pb-2.5 text-sm transition-colors duration-150',
              item.key === current
                ? 'font-medium text-foreground after:absolute after:inset-x-2 after:-bottom-px after:h-0.5 after:rounded-full after:bg-primary'
                : 'text-muted-foreground hover:text-foreground',
            )
          "
          :aria-current="item.key === current ? 'page' : undefined"
        >
          {{ item.label }}
        </RouterLink>
      </nav>

      <component :is="section?.component" v-if="section" />
      <p v-else class="panel p-6 text-sm text-muted-foreground">当前账号没有可用的配置分区。</p>
    </div>
  </AppShell>
</template>
