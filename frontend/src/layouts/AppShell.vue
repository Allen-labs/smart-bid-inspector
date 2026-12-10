<script setup lang="ts">
/** 外壳：左边侧栏，右边顶栏加可滚动的内容区。右下角的智能体是常驻入口。 */
import { onBeforeUnmount, onMounted, ref, computed, watch } from 'vue'

import AssistantDock from '@/components/assistant/AssistantDock.vue'
import OnboardingTour from '@/components/assistant/OnboardingTour.vue'
import TourCoach from '@/components/assistant/TourCoach.vue'
import { useAuth } from '@/composables/useAuth'
import CommandPalette from '@/components/common/CommandPalette.vue'
import SideNav from '@/components/layout/SideNav.vue'
import TopBar from '@/components/layout/TopBar.vue'

// 小屏：导航收成抽屉；大屏：侧栏常驻左侧
const mobileOpen = ref(false)
const auth = useAuth()

// 首次登录：智能体居中引导一次；之后常驻右下角。
// 账号菜单里的“再看一次引导”会把它重新打开——引导不该只能看一次。
const tourDone = ref(localStorage.getItem('sbi:onboarded') === '1')
const showTour = computed(() => !tourDone.value && auth.available.value && Boolean(auth.user.value))
watch(showTour, (value) => {
  if (value) localStorage.setItem('sbi:onboarded', '1')
})
function finishTour() {
  tourDone.value = true
}
/** 再看一次：不写 localStorage，只是把当前这次重新打开 */
function replayTour() {
  tourDone.value = false
}
onMounted(() => window.addEventListener('sbi:replay-tour', replayTour))
onBeforeUnmount(() => window.removeEventListener('sbi:replay-tour', replayTour))
const palette = ref<InstanceType<typeof CommandPalette> | null>(null)

// 全局快捷键：Ctrl/⌘ + K 打开命令面板
function onKeydown(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    palette.value?.show()
  }
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div class="flex h-screen overflow-hidden bg-background text-foreground">
    <a
      href="#main"
      class="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-sm focus:bg-card focus:px-3 focus:py-2 focus:text-sm focus:shadow-popover"
    >
      跳到正文
    </a>
    <SideNav :mobile-open="mobileOpen" @close="mobileOpen = false" />
    <div v-if="mobileOpen" class="fixed inset-0 z-30 bg-ink/50 lg:hidden" aria-hidden="true" @click="mobileOpen = false" />
    <div class="flex min-w-0 flex-1 flex-col">
      <TopBar @toggle-nav="mobileOpen = !mobileOpen" @open-palette="palette?.show()" />
      <main id="main" class="flex-1 overflow-y-auto">
        <!-- 底部多留一段空白：右下角的助手浮标是固定的，不留会被最后一行内容压住 -->
        <div class="page-enter mx-auto w-full max-w-[1760px] px-6 pt-5 pb-20">
          <slot />
        </div>
      </main>
    </div>
    <OnboardingTour v-if="showTour" @done="finishTour" />
    <AssistantDock v-else />
    <TourCoach />
    <CommandPalette ref="palette" />
  </div>
</template>
