<script setup lang="ts">
/**
 * 登录与首次初始化。
 * 左栏是产品门面（LoginScope：示波屏上的关系网络），右栏是登录卡。
 * 保留登录、首次设置管理员、服务正在启动三种状态的处理；登录成功后回到来处。
 * 启动命令与路径只放进“技术详情”折叠区。
 */
import { ArrowRight, Eye, EyeOff, LoaderCircle, Lock, RefreshCw, UserRound } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import BrandMark from '@/components/brand/BrandMark.vue'
import LoginScope from '@/components/login/LoginScope.vue'
import TechNote from '@/components/wizard/TechNote.vue'
import { Alert } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/composables/useAuth'
import { ApiError, START_HINT, errorText } from '@/lib/api'
import { useTheme } from '@/lib/theme'

const router = useRouter()
const route = useRoute()
const auth = useAuth()
// 登录页不在应用外壳里，主题的落地在别处不会执行：这里显式启用，深浅色跟着走
useTheme()

const username = ref('')
const password = ref('')
const confirm = ref('')
const displayName = ref('')
const reveal = ref(false)
const error = ref('')
const offline = ref(false)
const submitting = ref(false)
const retrying = ref(false)

const initializing = computed(() => !auth.state.value.initialized)

let pollTimer = 0

function stopPolling(): void {
  if (pollTimer) {
    window.clearInterval(pollTimer)
    pollTimer = 0
  }
}

/** 重新检查服务：连上之后清掉“正在启动”状态，停掉自动重试 */
async function checkService(): Promise<void> {
  retrying.value = true
  try {
    await auth.load(true)
    if (auth.available.value) {
      offline.value = false
      error.value = ''
      stopPolling()
    }
  } finally {
    retrying.value = false
  }
}

function startPolling(): void {
  stopPolling()
  pollTimer = window.setInterval(() => {
    void checkService()
  }, 5000)
}

onMounted(async () => {
  await auth.load(true)
  // 后端还没起来：如实说正在启动，页面自己每隔几秒重试
  if (!auth.available.value) {
    offline.value = true
    startPolling()
  }
})

onBeforeUnmount(stopPolling)

function toLogin(): void {
  const target = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
  void router.replace(target)
}

async function submitLogin(): Promise<void> {
  error.value = ''
  offline.value = false
  stopPolling()
  if (!username.value.trim() || !password.value) {
    error.value = '请输入登录名与密码。'
    return
  }
  submitting.value = true
  try {
    await auth.login(username.value.trim(), password.value)
    toast.success(`已登录：${auth.user.value?.display_name ?? username.value}`)
    toLogin()
  } catch (reason) {
    if (reason instanceof ApiError && reason.code === 'NET_UNREACHABLE') {
      offline.value = true
      startPolling()
    } else {
      error.value = errorText(reason)
    }
  } finally {
    submitting.value = false
  }
}

async function submitSetup(): Promise<void> {
  error.value = ''
  offline.value = false
  stopPolling()
  if (!username.value.trim() || !displayName.value.trim()) {
    error.value = '请填写登录名与姓名。'
    return
  }
  if (password.value.length < 8) {
    error.value = '密码至少 8 位。'
    return
  }
  if (password.value !== confirm.value) {
    error.value = '两次输入的密码不一致。'
    return
  }
  submitting.value = true
  try {
    await auth.setup({
      username: username.value.trim(),
      display_name: displayName.value.trim(),
      password: password.value,
    })
    toast.success('管理员账号已创建。')
    toLogin()
  } catch (reason) {
    if (reason instanceof ApiError && reason.code === 'NET_UNREACHABLE') {
      offline.value = true
      startPolling()
    } else {
      error.value = errorText(reason)
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="grid h-dvh overflow-hidden lg:grid-cols-[52fr_48fr]">
    <!-- 左：示波屏上的关系网络与产品介绍 -->
    <LoginScope />

    <!-- 右：登录卡 -->
    <main class="login-side relative flex items-center justify-center overflow-y-auto bg-background px-6 py-10 sm:px-12 lg:px-16">
      <!-- 右上角一行很轻的说明：只讲这是什么系统，不放账号 -->
      <p class="absolute top-8 right-10 hidden text-[12px] tracking-[0.12em] text-muted-foreground lg:block">
        招投标围标串标智能风险分析系统
      </p>
      <div class="w-full max-w-[420px]">
        <div class="login-in mb-7 lg:hidden">
          <BrandMark :size="34" tagline="围标串标风险分析" />
        </div>

        <section class="login-in rounded-screen border border-border bg-card px-8 py-10 shadow-card delay-1 sm:px-10 sm:py-11">
          <h2 class="text-[26px] leading-tight font-semibold tracking-tight">{{ initializing ? '设置管理员' : '登录' }}</h2>
          <p class="mt-2 text-[13px] leading-6 text-muted-foreground">{{ initializing ? '创建第一位管理员账号。' : '使用管理员分配的账号登录。' }}</p>
          <p v-if="initializing" class="mt-2 text-[13px] leading-6 text-muted-foreground">
            创建第一位管理员账号，之后由管理员分配成员的访问权限。
          </p>

          <Alert v-if="error && !offline" tone="error" class="mt-5">{{ error }}</Alert>

          <!-- 后端还没起来：如实说明，自动重试；技术细节收进折叠区 -->
          <div v-if="offline" class="mt-6">
            <p class="flex items-center gap-2 text-sm font-medium">
              <LoaderCircle :size="16" :stroke-width="1.75" class="animate-spin text-muted-foreground" />
              服务正在启动
            </p>
            <p class="mt-2 text-[13px] leading-6 text-muted-foreground">
              首次启动需要恢复数据，大约需要一分钟。页面会自动重试，也可以现在就重试一次。
            </p>
            <div class="mt-4">
              <Button variant="outline" size="sm" :disabled="retrying" @click="checkService()">
                <RefreshCw :size="14" :stroke-width="1.75" :class="retrying ? 'animate-spin' : ''" />
                {{ retrying ? '正在重试…' : '立即重试' }}
              </Button>
            </div>
            <TechNote title="技术详情" class="mt-4">
              <p>{{ START_HINT }}</p>
              <p>启动窗口里会打印进度，看到“服务已就绪”后刷新页面即可。</p>
            </TechNote>
          </div>

          <form v-else class="mt-8 grid gap-5" @submit.prevent="initializing ? submitSetup() : submitLogin()">
            <div class="grid gap-1.5">
              <Label for="username" class="text-[13.5px]">登录名</Label>
              <div class="relative">
                <UserRound :size="16" :stroke-width="1.75" class="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                <Input id="username" v-model="username" autocomplete="username" placeholder="登录名" class="h-11 pl-10 text-[14px]" />
              </div>
            </div>

            <div v-if="initializing" class="grid gap-1.5">
              <Label for="display-name" class="text-[13px]">姓名</Label>
              <Input id="display-name" v-model="displayName" autocomplete="name" placeholder="显示在报告记录单上" class="h-11 text-[14px]" />
            </div>

            <div class="grid gap-1.5">
              <div class="flex items-baseline justify-between gap-3">
                <Label for="password" class="text-[13.5px]">密码</Label>
                <span v-if="initializing" class="text-xs text-muted-foreground">至少 10 位，含两类字符</span>
              </div>
              <div class="relative">
                <Lock :size="16" :stroke-width="1.75" class="pointer-events-none absolute top-1/2 left-3.5 z-10 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                <Input
                  id="password"
                  v-model="password"
                  :type="reveal ? 'text' : 'password'"
                  :autocomplete="initializing ? 'new-password' : 'current-password'"
                  placeholder="密码"
                  class="h-11 pr-10 pl-10 text-[14px]"
                />
                <button
                  type="button"
                  class="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-muted-foreground transition-colors hover:text-foreground"
                  :aria-label="reveal ? '隐藏密码' : '显示密码'"
                  @click="reveal = !reveal"
                >
                  <EyeOff v-if="reveal" :size="16" :stroke-width="1.75" />
                  <Eye v-else :size="16" :stroke-width="1.75" />
                </button>
              </div>
            </div>

            <div v-if="initializing" class="grid gap-1.5">
              <Label for="confirm" class="text-[13px]">确认密码</Label>
              <Input id="confirm" v-model="confirm" type="password" autocomplete="new-password" placeholder="再次输入密码" class="h-11 text-[14px]" />
            </div>

            <Button type="submit" group class="mt-2 h-11 w-full justify-between px-4 text-[14.5px]" :disabled="submitting">
              <span class="inline-flex items-center gap-2">
                <LoaderCircle v-if="submitting" :size="15" class="animate-spin" />
                {{ submitting ? '正在验证…' : initializing ? '创建并进入' : '登录' }}
              </span>
              <ArrowRight v-if="!submitting" :size="15" :stroke-width="1.75" class="transition-transform duration-200 group-hover:translate-x-0.5" />
            </Button>
          </form>
        </section>

        <div class="login-in delay-2 mt-6 flex items-center justify-between gap-4 text-[12px] text-muted-foreground">
          <span>忘记密码请联系系统管理员</span>
          <span class="tracking-[0.1em] text-muted-foreground/70">内网部署 · 数据不出域</span>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
/* 右栏：极淡的点阵与一束主色晕，让白卡不是浮在一片死白上 */
.login-side::before {
    content: '';
    position: absolute;
    inset: 0;
    pointer-events: none;
    background-image: radial-gradient(var(--line-strong) 0.8px, transparent 0.8px);
    background-size: 22px 22px;
    opacity: 0.28;
    mask-image: radial-gradient(70% 60% at 50% 42%, #000 20%, transparent 100%);
}
.login-side::after {
    content: '';
    position: absolute;
    inset: 0;
    pointer-events: none;
    background: radial-gradient(42% 34% at 78% 8%, color-mix(in srgb, var(--primary) 7%, transparent), transparent 72%);
}
/* 卡片与页脚依次进入：240 毫秒，缓出 */
.login-in {
    animation: login-in 460ms var(--ease-out) both;
}
.delay-1 {
    animation-delay: 70ms;
}
.delay-2 {
    animation-delay: 150ms;
}
@keyframes login-in {
    from {
        opacity: 0;
        transform: translateY(10px);
    }
    to {
        opacity: 1;
        transform: none;
    }
}
</style>
