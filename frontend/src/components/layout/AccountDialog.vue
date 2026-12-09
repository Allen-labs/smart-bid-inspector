<script setup lang="ts">
/**
 * 个人设置：只读显示登录名与全局角色，修改显示姓名与密码。
 *
 * 全局角色由系统管理员在「系统管理 · 用户」里分配，个人不能在这里改。
 * 项目内角色（项目负责人 / 成员 / 复核人）属于项目成员关系，在项目工作台的「项目成员」页签里设置。
 */
import { useMutation } from '@tanstack/vue-query'
import { Info } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Alert } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuth } from '@/composables/useAuth'
import { ApiError, errorText } from '@/lib/api'
import { authApi } from '@/lib/api/admin'
import { displayNameOf } from '@/lib/identity'
import { ROLE_NAME } from '@/lib/types/settings'
import type { RoleCode } from '@/lib/types'

/** 后端角色代码到中文名的兜底：认不出的写“其他角色” */
const ROLE_LABEL: Partial<Record<RoleCode, string>> = ROLE_NAME

const open = defineModel<boolean>('open', { default: false })
const auth = useAuth()

const user = computed(() => auth.user.value)
const roleName = computed(() => {
  const current = user.value
  if (!current) return ''
  return current.role_name || ROLE_LABEL[current.role as RoleCode] || '其他角色'
})
const shownName = computed(() => (user.value ? displayNameOf(user.value) : ''))
/** 管理员是系统身份：界面统一显示“系统管理员”，不允许改成个人姓名。 */
const isAdmin = computed(() => user.value?.role === 'admin' || user.value?.role_name === '系统管理员')

const loading = ref(false)
const loadError = ref('')

const displayName = ref('')
const nameError = ref('')

const oldPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const passwordError = ref('')

/** 403 单独说清；原密码错误等后端提示原样显示。 */
function actionErrorText(error: unknown): string {
  if (error instanceof ApiError && error.status === 403) {
    return '当前账号没有这个操作的权限，请联系系统管理员。'
  }
  return errorText(error)
}

async function loadAccount() {
  loading.value = true
  loadError.value = ''
  nameError.value = ''
  passwordError.value = ''
  oldPassword.value = ''
  newPassword.value = ''
  confirmPassword.value = ''
  try {
    await auth.load(true)
    if (!auth.user.value) {
      loadError.value = '没有读取到当前账号信息，请重新登录后再试。'
      return
    }
    displayName.value = isAdmin.value
      ? '系统管理员'
      : (auth.user.value.display_name ?? '').trim() || displayNameOf(auth.user.value)
  } finally {
    loading.value = false
  }
}

watch(open, (value) => {
  if (value) void loadAccount()
})

const { mutate: saveName, isPending: savingName } = useMutation({
  mutationFn: () => authApi.updateMe({ display_name: displayName.value.trim() }),
  onSuccess: async () => {
    await auth.load(true)
    displayName.value = auth.user.value ? displayNameOf(auth.user.value) : displayName.value.trim()
    toast.success('显示姓名已更新')
  },
  onError: (error) => {
    nameError.value = actionErrorText(error)
  },
})

const { mutate: changePassword, isPending: savingPassword } = useMutation({
  mutationFn: () =>
    authApi.updateMe({ old_password: oldPassword.value, new_password: newPassword.value }),
  onSuccess: async () => {
    oldPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    passwordError.value = ''
    // 后端改密后已经换了当前会话，这里刷新一次账号状态
    await auth.load(true)
    toast.success('密码已修改。其他设备上的登录已失效，本机保持登录。')
  },
  onError: (error) => {
    passwordError.value = actionErrorText(error)
  },
})

const displayNameChanged = computed(() => {
  const stored = (user.value?.display_name ?? '').trim()
  return displayName.value.trim() !== stored
})

const canSaveName = computed(
  () => !isAdmin.value && displayName.value.trim().length > 0 && displayNameChanged.value && !savingName.value,
)

const passwordTooShort = computed(() => newPassword.value.length > 0 && newPassword.value.length < 8)
const passwordMismatch = computed(
  () => confirmPassword.value.length > 0 && confirmPassword.value !== newPassword.value,
)
const canSavePassword = computed(
  () =>
    oldPassword.value.length > 0 &&
    newPassword.value.length >= 8 &&
    confirmPassword.value === newPassword.value &&
    !savingPassword.value,
)

function submitName() {
  nameError.value = ''
  if (!displayName.value.trim()) {
    nameError.value = '显示姓名不能为空'
    return
  }
  saveName()
}

function submitPassword() {
  passwordError.value = ''
  if (!oldPassword.value) {
    passwordError.value = '请输入原密码'
    return
  }
  if (newPassword.value.length < 8) {
    passwordError.value = '新密码至少 8 位'
    return
  }
  if (confirmPassword.value !== newPassword.value) {
    passwordError.value = '两次输入的新密码不一致'
    return
  }
  changePassword()
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-[520px]">
      <DialogHeader>
        <DialogTitle>个人设置</DialogTitle>
        <DialogDescription>
          登录名与全局角色为只读；全局角色由系统管理员分配。项目内按分组协作，成员由配置页的分组与权限管理。
        </DialogDescription>
      </DialogHeader>

      <div v-if="loading" class="space-y-3" aria-label="正在读取账号信息">
        <Skeleton class="h-5 w-40" />
        <Skeleton class="h-9 w-full" />
        <Skeleton class="h-9 w-full" />
        <p class="text-xs text-muted-foreground">正在读取账号信息…</p>
      </div>

      <Alert v-else-if="loadError" tone="error" :icon="Info">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span>{{ loadError }}</span>
          <Button variant="outline" size="sm" @click="loadAccount">重新读取</Button>
        </div>
      </Alert>

      <div v-else-if="user" class="space-y-5">
        <section class="rounded-md border border-border bg-muted/40 p-3.5">
          <div class="grid grid-cols-[84px_1fr] items-center gap-y-2 text-sm">
            <span class="text-muted-foreground">登录名</span>
            <span class="tabular-nums text-foreground">{{ user.username }}</span>
            <span class="text-muted-foreground">显示姓名</span>
            <span class="font-medium text-foreground">{{ shownName }}</span>
            <span class="text-muted-foreground">全局角色</span>
            <span><Badge variant="secondary">{{ roleName }}</Badge></span>
          </div>
          <p class="mt-3 text-xs leading-relaxed text-muted-foreground">
            全局角色决定账号在系统里能做什么；项目内角色（项目负责人、成员、复核人）只决定在本项目里的分工，两者不是一回事。
          </p>
        </section>

        <form class="space-y-2" novalidate @submit.prevent="submitName">
          <Label for="account-display-name">显示姓名</Label>
          <div class="flex items-start gap-2">
            <Input
              id="account-display-name"
              v-model="displayName"
              maxlength="100"
              autocomplete="name"
              placeholder="请输入显示姓名"
              :disabled="isAdmin"
            />
            <Button type="submit" class="shrink-0" :disabled="!canSaveName">
              {{ savingName ? '正在保存…' : '保存' }}
            </Button>
          </div>
          <p class="text-xs leading-relaxed text-muted-foreground">
            <template v-if="isAdmin">
              系统管理员账号在界面上一律显示为“系统管理员”，不能改成个人姓名。
            </template>
            <template v-else>显示在复核记录、风险分析报告等位置。</template>
          </p>
          <p v-if="nameError" class="text-sm text-destructive">{{ nameError }}</p>
        </form>

        <form class="space-y-3 border-t border-border pt-4" novalidate @submit.prevent="submitPassword">
          <div>
            <p class="text-sm font-medium text-foreground">修改密码</p>
            <p class="mt-0.5 text-xs leading-relaxed text-muted-foreground">
              需要先输入原密码。修改成功后其他设备上的登录会失效，本机保持登录。
            </p>
          </div>

          <div class="space-y-1.5">
            <Label for="account-old-password">原密码</Label>
            <Input
              id="account-old-password"
              v-model="oldPassword"
              type="password"
              maxlength="200"
              autocomplete="current-password"
            />
          </div>

          <div class="space-y-1.5">
            <Label for="account-new-password">新密码</Label>
            <Input
              id="account-new-password"
              v-model="newPassword"
              type="password"
              maxlength="200"
              placeholder="至少 8 位"
              autocomplete="new-password"
            />
            <p v-if="passwordTooShort" class="text-xs text-destructive">新密码至少 8 位</p>
          </div>

          <div class="space-y-1.5">
            <Label for="account-confirm-password">再输一次新密码</Label>
            <Input
              id="account-confirm-password"
              v-model="confirmPassword"
              type="password"
              maxlength="200"
              placeholder="与新密码一致"
              autocomplete="new-password"
            />
            <p v-if="passwordMismatch" class="text-xs text-destructive">两次输入的新密码不一致</p>
          </div>

          <p v-if="passwordError" class="text-sm text-destructive">{{ passwordError }}</p>

          <div class="flex justify-end">
            <Button type="submit" :disabled="!canSavePassword">
              {{ savingPassword ? '正在修改…' : '修改密码' }}
            </Button>
          </div>
        </form>
      </div>

      <p v-else class="text-sm text-muted-foreground">未获取到当前账号信息。</p>
    </DialogContent>
  </Dialog>
</template>
