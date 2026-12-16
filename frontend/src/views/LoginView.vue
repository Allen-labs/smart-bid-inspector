<script setup lang="ts">
/**
 * 登录与首次初始化。
 * 左栏是产品门面（LoginScope：品牌 + 双页对照主视觉 + 六项能力），右栏是白底登录表单。
 * 保留登录、首次设置管理员、服务正在启动三种状态的处理；登录成功后回到来处。
 * 启动命令与路径只放进“技术细节”折叠区。
 */
import { ArrowRight, Check, LoaderCircle, PlayCircle, RefreshCw } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import BrandMark from '@/components/brand/BrandMark.vue'
import LoginScope from '@/components/login/LoginScope.vue'
import TechNote from '@/components/wizard/TechNote.vue'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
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
const demoOpen = ref(false)

const initializing = computed(() => !auth.state.value.initialized)

let pollTimer = 0

function stopPolling(): void {
  if (pollTimer) {
    window.clearInterval(pollTimer)
    pollTimer = 0
  }
}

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
  <div class="grid h-dvh overflow-hidden lg:grid-cols-[minmax(0,1fr)_minmax(480px,44%)]">
    <!-- 左：产品门面：品牌、双页对照主视觉与六项能力 -->
    <div class="hidden h-dvh overflow-hidden lg:block">
      <LoginScope />
    </div>

    <!-- 右：登录表单（白底、无外框卡片，与定稿一致） -->
    <main class="lgp-auth relative flex flex-col items-center justify-center overflow-y-auto bg-white px-6 py-10 lg:border-l lg:border-[#e2e6eb] lg:px-10 lg:pt-14 lg:pb-24">
      <div class="w-full max-w-[340px]">
        <div class="mb-7 lg:hidden">
          <BrandMark :size="36" tagline="围标串标风险分析" />
        </div>

        <form class="lgp-form" @submit.prevent="initializing ? submitSetup() : submitLogin()">
          <h2>{{ initializing ? '设置管理员' : '登录' }}</h2>
          <p v-if="initializing">创建第一位管理员账号，之后由管理员分配成员的访问权限。</p>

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

          <template v-else>
            <div class="field">
              <Label for="username">登录名</Label>
              <Input id="username" v-model="username" autocomplete="username" placeholder="登录名" />
            </div>

            <div v-if="initializing" class="field">
              <Label for="display-name">姓名</Label>
              <Input id="display-name" v-model="displayName" autocomplete="name" placeholder="显示在报告记录单上" />
            </div>

            <div class="field">
              <Label for="password">密码</Label>
              <div class="password-wrap">
                <Input
                  id="password"
                  v-model="password"
                  :type="reveal ? 'text' : 'password'"
                  :autocomplete="initializing ? 'new-password' : 'current-password'"
                  placeholder="密码"
                />
                <button
                  type="button"
                  class="password-toggle"
                  :aria-label="reveal ? '隐藏密码' : '显示密码'"
                  @click="reveal = !reveal"
                >
                  {{ reveal ? '隐藏' : '显示' }}
                </button>
              </div>
              <p v-if="initializing" class="mt-1.5 text-[12px] text-muted-foreground">至少 10 位，含两类字符</p>
            </div>

            <div v-if="initializing" class="field">
              <Label for="confirm">确认密码</Label>
              <Input id="confirm" v-model="confirm" type="password" autocomplete="new-password" placeholder="再次输入密码" />
            </div>

            <button type="submit" class="lgp-submit" :disabled="submitting">
              <span>{{ submitting ? '正在验证…' : initializing ? '创建并进入' : '登录' }}</span>
              <ArrowRight v-if="!submitting" :size="17" :stroke-width="1.75" aria-hidden="true" />
            </button>

            <p class="lgp-help">忘记密码请联系管理员</p>
            <button type="button" class="lgp-demo" @click="demoOpen = true">
              <PlayCircle :size="17" :stroke-width="1.75" aria-hidden="true" />
              查看演示
              <span>约 70 秒</span>
            </button>
          </template>
        </form>
      </div>

      <div class="lgp-trust">
        <Check :size="13" :stroke-width="1.75" aria-hidden="true" />
        内网部署 · 数据不出域
      </div>

      <Dialog v-model:open="demoOpen">
        <DialogContent class="max-h-[92vh] gap-0 overflow-hidden p-0 sm:max-w-[960px]">
          <DialogHeader class="border-b border-border px-6 py-4 text-left">
            <DialogTitle>慧眼识标 · 完整流程演示</DialogTitle>
            <DialogDescription>新建项目 → 上传招标与投标材料 → 分析 → 生成报告</DialogDescription>
          </DialogHeader>
          <div class="bg-slate-950">
            <video class="aspect-[16/10] w-full" controls playsinline preload="metadata" poster="/demo/closed-loop-poster.jpg">
              <source src="/demo/closed-loop.mp4" type="video/mp4" />
              当前浏览器不支持视频播放。
            </video>
          </div>
          <p class="px-6 py-3 text-xs leading-5 text-muted-foreground">演示使用构造项目数据，展示从新建项目到报告导出的完整流程；实际结果以现场材料与运行记录为准。</p>
        </DialogContent>
      </Dialog>
    </main>
  </div>
</template>

<style scoped>
.lgp-auth {
  position: relative;
  animation: lgp-in 0.6s cubic-bezier(0.16, 1, 0.3, 1) 0.08s both;
}
@keyframes lgp-in {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
@media (prefers-reduced-motion: reduce) {
  .lgp-auth {
    animation: none;
  }
}
.lgp-form {
  width: 340px;
  max-width: 100%;
}
.lgp-form h2 {
  margin-bottom: 30px;
  font-size: 27px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: #17202e;
}
.lgp-form > p:not(.lgp-help) {
  margin: -16px 0 26px;
  color: #667386;
  font-size: 14px;
}
.lgp-form .field + .field {
  margin-top: 20px;
}
.lgp-form .field :deep(label) {
  display: block;
  margin-bottom: 8px;
  line-height: 1.6;
  color: #465365;
  font-size: 13px;
  font-weight: 500;
}
.lgp-form .field :deep(input) {
  width: 100%;
  height: 45px;
  border-radius: 8px;
  border: 1px solid #c9d1dd;
  padding: 0 12px;
  font-size: 14.5px;
  color: #17202e;
  background: #fff;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.lgp-form .field :deep(input::placeholder) {
  color: #96a1b1;
}
.lgp-form .field :deep(input:focus) {
  outline: none;
  border-color: #2f5bd8;
  box-shadow: 0 0 0 3px rgba(47, 91, 216, 0.22);
}
.password-wrap {
  position: relative;
}
.password-wrap :deep(input) {
  padding-right: 56px;
}
.password-toggle {
  position: absolute;
  top: 0;
  right: 0;
  height: 45px;
  padding: 0 12px;
  border: 0;
  background: transparent;
  color: #667386;
  font-size: 13px;
  cursor: pointer;
}
.password-toggle:hover {
  color: #17202e;
}
.lgp-submit {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  width: 100%;
  height: 46px;
  margin-top: 28px;
  border: 0;
  border-radius: 8px;
  background: #2f5bd8;
  color: #fff;
  font-size: 15px;
  font-weight: 500;
  letter-spacing: 0.06em;
  cursor: pointer;
  transition: background 0.15s ease;
}
.lgp-submit:hover {
  background: #2447b8;
}
.lgp-submit:disabled {
  opacity: 0.6;
  cursor: default;
}
.lgp-demo {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  height: 42px;
  margin-top: 22px;
  border: 1px solid #c9d1dd;
  border-radius: 8px;
  background: #fff;
  color: #2447b8;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.lgp-demo span {
  color: #8592a5;
  font-size: 12px;
  font-weight: 400;
}
.lgp-demo:hover {
  border-color: #2f5bd8;
  background: #f5f8fe;
}
.lgp-help {
  margin: 18px 0 0;
  color: #667386;
  font-size: 12.5px;
  text-align: center;
}
.lgp-trust {
  position: absolute;
  right: 0;
  bottom: 30px;
  left: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: #667386;
  font-size: 12px;
}
@media (max-width: 1023px) {
  .lgp-trust {
    position: static;
    margin-top: 30px;
  }
}
</style>
