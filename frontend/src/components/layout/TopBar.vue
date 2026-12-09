<script setup lang="ts">
/** 顶栏：左边是当前页的标题与一句话说明，右边是搜索、通知、深浅色和账号。 */
import { Compass, LogOut, Menu, Moon, Search, Sun, UserRound } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AccountDialog from '@/components/layout/AccountDialog.vue'
import NotificationMenu from '@/components/layout/NotificationMenu.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useAuth } from '@/composables/useAuth'
import { displayNameOf } from '@/lib/identity'
import { useTheme } from '@/lib/theme'

const route = useRoute()
const router = useRouter()
defineEmits<{ toggleNav: []; openPalette: [] }>()

const { theme, toggleTheme } = useTheme()
const auth = useAuth()
const accountOpen = ref(false)

const title = computed(() => String(route.meta.title ?? '慧眼识标'))
const note = computed(() => String(route.meta.note ?? ''))
/** 管理员账号统一显示“系统管理员”，不把个人姓名带到界面。 */
const displayName = computed(() => (auth.user.value ? displayNameOf(auth.user.value) : ''))

const roleName = computed(() => auth.user.value?.role_name ?? '')

/** 再看一次引导：外壳监听这个事件重新打开首次引导 */
function replayTour() {
  window.dispatchEvent(new CustomEvent('sbi:replay-tour'))
}

async function logout() {
  await auth.logout()
  await router.push('/login')
}
</script>

<template>
  <header data-topbar class="sticky top-0 z-20 flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-card px-4 sm:px-6">
    <div class="flex min-w-0 items-baseline gap-3">
      <Button variant="ghost" size="icon-sm" class="lg:hidden self-center" aria-label="打开导航" @click="$emit('toggleNav')">
        <Menu :size="16" :stroke-width="1.75" />
      </Button>
      <h1 class="truncate text-[20px] leading-tight font-semibold tracking-tight text-foreground">{{ title }}</h1>
      <span v-if="note" class="hidden truncate text-[12.5px] text-muted-foreground sm:inline">{{ note }}</span>
    </div>

    <div class="flex shrink-0 items-center gap-1.5">
      <button
        type="button"
        class="hidden h-8 items-center gap-2 rounded-sm border border-border bg-card px-2.5 text-[13px] text-muted-foreground transition-colors duration-150 hover:border-line-strong hover:text-foreground md:inline-flex"
        aria-label="搜索（Ctrl+K）"
        @click="$emit('openPalette')"
      >
        <Search :size="15" :stroke-width="1.75" aria-hidden="true" />
        搜索项目、投标人
        <kbd class="rounded-xs border border-border bg-muted px-1.5 text-xs tracking-[0.06em] text-muted-foreground">Ctrl K</kbd>
      </button>

      <NotificationMenu v-if="auth.has('notification.configure') || auth.user.value" />

      <Button
        variant="ghost"
        size="icon-sm"
        :aria-label="theme === 'dark' ? '切换到浅色' : '切换到深色'"
        :title="theme === 'dark' ? '切换到浅色' : '切换到深色'"
        @click="toggleTheme"
      >
        <Sun v-if="theme === 'dark'" :size="16" :stroke-width="1.75" />
        <Moon v-else :size="16" :stroke-width="1.75" />
      </Button>

      <DropdownMenu v-if="auth.user.value">
        <DropdownMenuTrigger as-child>
          <button
            type="button"
            class="ml-1 flex h-8 items-center gap-2 rounded-sm px-2 text-sm transition-colors duration-150 hover:bg-muted"
            aria-label="当前用户与账户菜单"
          >
            <span class="flex size-6 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">
              {{ displayName.slice(0, 1) }}
            </span>
            <span class="hidden max-w-[120px] truncate md:inline">{{ displayName }}</span>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" class="w-52">
          <DropdownMenuLabel class="font-normal">
            <p class="text-sm font-medium">{{ displayName }}</p>
            <p v-if="roleName" class="text-xs text-muted-foreground">{{ roleName }}</p>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem @select="accountOpen = true">
            <UserRound :size="15" :stroke-width="1.75" />
            个人设置
          </DropdownMenuItem>
          <DropdownMenuItem @select="replayTour">
            <Compass :size="15" :stroke-width="1.75" />
            再看一次引导
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem @select="logout">
            <LogOut :size="15" :stroke-width="1.75" />
            退出登录
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <RouterLink
        v-else-if="auth.available.value"
        to="/login"
        class="ml-1 inline-flex h-8 items-center rounded-sm px-2.5 text-sm text-primary transition-colors duration-150 hover:bg-primary-soft"
      >
        登录
      </RouterLink>
      <AccountDialog v-model:open="accountOpen" />
    </div>
  </header>
</template>
