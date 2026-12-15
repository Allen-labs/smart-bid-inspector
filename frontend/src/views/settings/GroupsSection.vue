<script setup lang="ts">
/**
 * 分组与权限：左边按角色分工（管理员、领导、复核人、经办人），右边成员表；
 * 可以建人、改显示名、改角色、重置密码、停用启用。
 * 下面一张“角色能做什么”的表：权限点来自服务端 /api/roles，不在前端另写一份。
 * 账号与权限都来自真实接口；显示名可以配置，界面上不出现真实姓名之外的个人信息。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { KeyRound, Minus, UserCheck, UserPlus, Users, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Pagination } from '@/components/ui/pagination'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { settingsSource } from '@/lib/data/settings'
import { formatTime } from '@/lib/format'
import {
  ACCOUNT_STATUS_NAME,
  ROLE_NAME,
  SETTINGS_ROLES,
  type Account,
  type CreateAccountInput,
  type SettingsRole,
} from '@/lib/types/settings'

const ALL = '__all__'

const queryClient = useQueryClient()

const workspaceQuery = useQuery({
  queryKey: ['settings', 'workspace'],
  queryFn: () => settingsSource.getWorkspace(),
})

const groups = computed(() => workspaceQuery.data.value?.groups ?? [])
const accounts = computed(() => workspaceQuery.data.value?.accounts ?? [])
const permissions = computed(() => workspaceQuery.data.value?.permissions ?? null)
const accountStats = computed<StatBandItem[]>(() => {
  const list = accounts.value
  const active = list.filter((account) => account.status !== 'disabled').length
  const admins = list.filter((account) => account.role === 'admin').length
  const reviewers = list.filter((account) => account.role === 'reviewer').length
  return [
    { label: '成员账号', value: list.length, unit: '个', tone: 'primary' },
    { label: '启用中', value: active, unit: '个', tone: 'ok' },
    { label: '已停用', value: list.length - active, unit: '个', tone: list.length - active ? 'suspect' : 'muted' },
    { label: '管理员', value: admins, unit: '个' },
    { label: '复核人', value: reviewers, unit: '个' },
    { label: '分组', value: groups.value.length, unit: '个' },
  ]
})


const selectedGroupId = ref(ALL)
const selectedGroup = computed(() => groups.value.find((group) => group.id === selectedGroupId.value) ?? null)

function memberCount(groupId: string): number {
  return accounts.value.filter((account) => account.group_ids.includes(groupId)).length
}

function groupNamesOf(account: Account): string {
  return account.group_ids
    .map((id) => groups.value.find((group) => group.id === id)?.name ?? '')
    .filter(Boolean)
    .join('、')
}

const ROLE_ORDER: SettingsRole[] = ['admin', 'leader', 'reviewer', 'operator']

/** 成员表分页：真实项目里一个组几十人，一次全铺开会很长 */
const PAGE_SIZE = 8
const page = ref(1)

const members = computed(() =>
  accounts.value
    .filter((account) => selectedGroupId.value === ALL || account.group_ids.includes(selectedGroupId.value))
    .slice()
    .sort((a, b) => {
      const roleDiff = ROLE_ORDER.indexOf(a.role) - ROLE_ORDER.indexOf(b.role)
      if (roleDiff !== 0) return roleDiff
      return a.username.localeCompare(b.username)
    }),
)

const pagedMembers = computed(() => members.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE))

// 换分组就回到第一页
watch(selectedGroupId, () => {
  page.value = 1
})

/* ---------------------------------- 行内操作 ---------------------------------- */

function invalidate() {
  void queryClient.invalidateQueries({ queryKey: ['settings', 'workspace'] })
}

const updateMutation = useMutation({
  mutationFn: ({
    id,
    input,
  }: {
    id: string
    input: { display_name?: string; role?: SettingsRole; status?: 'active' | 'disabled'; password?: string }
    done?: string
  }) => settingsSource.updateAccount(id, input),
  onSuccess: (_result, input) => {
    invalidate()
    renameTarget.value = null
    stopTarget.value = null
    if (input.done) toast.success(input.done)
  },
  onError: () => toast.error('保存失败，请重试'),
})

function changeRole(account: Account, value: unknown) {
  const role = value as SettingsRole
  if (!SETTINGS_ROLES.includes(role) || role === account.role) return
  updateMutation.mutate({
    id: account.id,
    input: { role },
    done: `已把「${account.display_name}」的角色改为${ROLE_NAME[role]}`,
  })
}

function requestToggle(account: Account, enabled: boolean) {
  if (enabled) {
    updateMutation.mutate({ id: account.id, input: { status: 'active' } })
    return
  }
  stopTarget.value = account
}

const stopTarget = ref<Account | null>(null)

function confirmStop() {
  const account = stopTarget.value
  if (!account) return
  updateMutation.mutate({ id: account.id, input: { status: 'disabled' } })
}

/* ---------------------------------- 改显示名 ---------------------------------- */

const renameTarget = ref<Account | null>(null)
const renameValue = ref('')

watch(renameTarget, (account) => {
  renameValue.value = account?.display_name ?? ''
})

const renameSaving = computed(() => updateMutation.isPending.value)

function submitRename() {
  const account = renameTarget.value
  const name = renameValue.value.trim()
  if (!account || !name || name === account.display_name || renameSaving.value) return
  updateMutation.mutate({ id: account.id, input: { display_name: name } })
  toast.success(`显示名已改为「${name}」`)
}

/* ---------------------------------- 重置密码 ---------------------------------- */

const passwordTarget = ref<Account | null>(null)
const passwordValue = ref('')
const passwordError = ref('')

watch(passwordTarget, () => {
  passwordValue.value = ''
  passwordError.value = ''
})

const passwordMutation = useMutation({
  mutationFn: (input: { account: Account; password: string }) =>
    settingsSource.updateAccount(input.account.id, { password: input.password }),
  onSuccess: (_result, input) => {
    invalidate()
    passwordTarget.value = null
    toast.success(`已重置「${input.account.display_name}」的密码`)
  },
  onError: () => toast.error('重置失败，请重试'),
})

function submitPassword() {
  const account = passwordTarget.value
  if (!account) return
  if (passwordValue.value.length < 8) {
    passwordError.value = '初始密码至少 8 位。'
    return
  }
  passwordError.value = ''
  passwordMutation.mutate({ account, password: passwordValue.value })
}

/* ---------------------------------- 新建账号 ---------------------------------- */

const createOpen = ref(false)
const createForm = ref({ display_name: '', username: '', role: 'operator' as SettingsRole, password: '', groupIds: [] as string[] })

watch(createOpen, (open) => {
  if (open) {
    createForm.value = { display_name: '', username: '', role: 'operator', password: '', groupIds: selectedGroupId.value === ALL ? [] : [selectedGroupId.value] }
  }
})

const createMutation = useMutation({
  mutationFn: (input: CreateAccountInput) => settingsSource.createAccount(input),
  onSuccess: (account) => {
    invalidate()
    createOpen.value = false
    toast.success(`已新建账号「${account.display_name}」`)
  },
  onError: (error: unknown) => toast.error(error instanceof Error ? error.message : '新建失败，请重试'),
})

const createError = computed(() => {
  const form = createForm.value
  if (form.password.length > 0 && form.password.length < 8) return '初始密码至少 8 位。'
  return ''
})

const canCreate = computed(
  () =>
    createForm.value.display_name.trim().length > 0 &&
    createForm.value.username.trim().length > 0 &&
    createForm.value.password.length >= 8,
)

function submitCreate() {
  if (!canCreate.value || createMutation.isPending.value) return
  createMutation.mutate({
    display_name: createForm.value.display_name.trim(),
    username: createForm.value.username.trim(),
    role: createForm.value.role,
    group_ids: createForm.value.groupIds,
    password: createForm.value.password,
  })
}

function toggleGroup(groupId: string, checked: boolean) {
  const set = new Set(createForm.value.groupIds)
  if (checked) set.add(groupId)
  else set.delete(groupId)
  createForm.value.groupIds = [...set]
}
</script>

<template>
  <div class="space-y-5">
    <!-- 加载骨架 -->
    <template v-if="workspaceQuery.isPending.value">
      <div class="grid gap-5 xl:grid-cols-[280px_minmax(0,1fr)]">
        <div class="panel p-4 space-y-2">
          <Skeleton v-for="row in 5" :key="row" class="h-12 w-full" />
        </div>
        <div class="panel p-5 space-y-3">
          <Skeleton class="h-6 w-56" />
          <Skeleton v-for="row in 6" :key="row" class="h-10 w-full" />
        </div>
      </div>
      <div class="panel p-5 space-y-3">
        <Skeleton class="h-6 w-40" />
        <Skeleton v-for="row in 6" :key="row" class="h-9 w-full" />
      </div>
    </template>

    <ErrorNotice v-else-if="workspaceQuery.error.value" :error="workspaceQuery.error.value" @retry="workspaceQuery.refetch()" />

    <template v-else>
      <StatBand :items="accountStats" />
      <div class="grid items-start gap-5 xl:grid-cols-[280px_minmax(0,1fr)]">
        <!-- 分组列表 -->
        <Panel title="分组" :description="`${groups.length} 个分组`" flush>
          <nav class="p-2" aria-label="分组列表">
            <button
              type="button"
              class="flex w-full items-center justify-between gap-3 rounded-sm px-3 py-2.5 text-left transition-colors duration-150 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-primary"
              :class="selectedGroupId === ALL ? 'bg-primary-soft' : ''"
              @click="selectedGroupId = ALL"
            >
              <span class="flex min-w-0 items-center gap-2 text-sm" :class="selectedGroupId === ALL ? 'font-medium text-primary' : 'text-foreground'">
                <Users :size="15" :stroke-width="1.75" class="shrink-0" aria-hidden="true" />
                全部成员
              </span>
              <span class="text-xs text-muted-foreground tabular-nums">{{ accounts.length }}</span>
            </button>
            <button
              v-for="group in groups"
              :key="group.id"
              type="button"
              class="flex w-full items-center justify-between gap-3 rounded-sm px-3 py-2.5 text-left transition-colors duration-150 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-primary"
              :class="selectedGroupId === group.id ? 'bg-primary-soft' : ''"
              @click="selectedGroupId = group.id"
            >
              <span class="min-w-0">
                <span class="block truncate text-sm" :class="selectedGroupId === group.id ? 'font-medium text-primary' : 'text-foreground'">
                  {{ group.name }}
                </span>
                <span class="mt-0.5 block text-xs text-muted-foreground">
                  {{ memberCount(group.id) }} 名成员
                </span>
              </span>
            </button>
          </nav>
        </Panel>

        <!-- 成员表 -->
        <Panel
          :title="selectedGroupId === ALL ? '全部成员' : (selectedGroup?.name ?? '成员')"
          :description="`${members.length} 名成员。停用后立即退出登录、无法再进入；随时可以重新启用。`"
          flush
        >
          <template #actions>
            <Button size="sm" @click="createOpen = true">
              <UserPlus :size="15" :stroke-width="1.75" aria-hidden="true" />
              新建账号
            </Button>
          </template>

          <EmptyState
            v-if="!members.length"
            class="m-5 border-none"
            :icon="Users"
            title="这个分组还没有成员"
            description="建一个账号并选入这个分组，组里的项目就能一起看、一起处理。"
          >
            <Button @click="createOpen = true">
              <UserPlus :size="15" :stroke-width="1.75" aria-hidden="true" />
              新建账号
            </Button>
          </EmptyState>

          <Table v-else>
            <TableHeader>
              <TableRow class="bg-muted/50 hover:bg-muted/50">
                <TableHead scope="col" class="pl-5">显示名</TableHead>
                <TableHead scope="col" class="w-44">登录名</TableHead>
                <TableHead scope="col" class="w-36">角色</TableHead>
                <TableHead scope="col" class="w-24">状态</TableHead>
                <TableHead scope="col" class="w-28">加入时间</TableHead>
                <TableHead scope="col" class="w-56 pr-5"><span class="sr-only">操作</span></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow v-for="account in pagedMembers" :key="account.id" class="h-14 transition-colors duration-150 hover:bg-muted/60">
                <TableCell class="pl-5">
                  <p class="font-medium text-foreground">{{ account.display_name }}</p>
                  <p v-if="selectedGroupId === ALL && groupNamesOf(account)" class="mt-0.5 truncate text-xs text-muted-foreground" :title="groupNamesOf(account)">
                    {{ groupNamesOf(account) }}
                  </p>
                </TableCell>
                <TableCell class="text-[13px] text-muted-foreground tabular-nums">{{ account.username }}</TableCell>
                <TableCell>
                  <Select :model-value="account.role" :disabled="updateMutation.isPending.value" @update:model-value="(value) => changeRole(account, value)">
                    <SelectTrigger class="h-7 w-28 text-[13px]" :aria-label="`修改「${account.display_name}」的角色`">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem v-for="role in SETTINGS_ROLES" :key="role" :value="role">{{ ROLE_NAME[role] }}</SelectItem>
                    </SelectContent>
                  </Select>
                </TableCell>
                <TableCell>
                  <span class="inline-flex items-center gap-1.5 text-[13px]" :class="account.status === 'active' ? 'text-grade-ok' : 'text-muted-foreground'">
                    <span class="size-1.5 shrink-0 rounded-full" :class="account.status === 'active' ? 'bg-grade-ok-solid' : 'bg-grade-pending-solid'" aria-hidden="true" />
                    {{ ACCOUNT_STATUS_NAME[account.status] }}
                  </span>
                </TableCell>
                <TableCell class="text-[13px] text-muted-foreground tabular-nums">{{ formatTime(account.joined_at, false) }}</TableCell>
                <TableCell class="pr-5">
                  <div class="flex items-center justify-end gap-1">
                    <Button variant="ghost" size="xs" @click="renameTarget = account">改显示名</Button>
                    <Button variant="ghost" size="xs" @click="passwordTarget = account">
                      <KeyRound :size="13" :stroke-width="1.75" aria-hidden="true" />
                      重置密码
                    </Button>
                    <label class="ml-1 flex items-center gap-1.5 text-xs text-muted-foreground">
                      <Switch
                        :model-value="account.status === 'active'"
                        :disabled="updateMutation.isPending.value"
                        :aria-label="`${account.display_name}的账号${account.status === 'active' ? '已启用，点击停用' : '已停用，点击启用'}`"
                        @update:model-value="(value: boolean) => requestToggle(account, value)"
                      />
                    </label>
                  </div>
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>
          <div v-if="members.length > PAGE_SIZE" class="border-t border-border px-5 py-3">
            <Pagination :page="page" :page-size="PAGE_SIZE" :total="members.length" @change="(value) => (page = value)" />
          </div>
        </Panel>
      </div>

      <!-- 角色能做什么 -->
      <Panel
        v-if="permissions"
        title="角色能做什么"
        description="权限按分组生效：组内成员一起处理，没有逐级审批；复核由组里有复核权限的任何成员完成。"
        flush
      >
        <Table>
          <TableHeader>
            <TableRow class="bg-muted/50 hover:bg-muted/50">
              <TableHead scope="col" class="pl-5">权限</TableHead>
              <TableHead v-for="role in permissions.roles" :key="role" scope="col" class="w-28 text-center">{{ ROLE_NAME[role] }}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-for="capability in permissions.capabilities" :key="capability.key" class="h-11 transition-colors duration-150 hover:bg-muted/60">
              <TableCell class="pl-5 text-[13px] text-foreground">{{ capability.label }}</TableCell>
              <TableCell v-for="role in permissions.roles" :key="role" class="text-center">
                <template v-if="capability.roles[role]">
                  <UserCheck :size="15" :stroke-width="1.75" class="mx-auto text-foreground" aria-hidden="true" />
                  <span class="sr-only">可以</span>
                </template>
                <template v-else>
                  <Minus :size="15" :stroke-width="1.75" class="mx-auto text-muted-foreground/40" aria-hidden="true" />
                  <span class="sr-only">不可以</span>
                </template>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </Panel>
    </template>
  </div>

  <!-- 新建账号 -->
  <Dialog v-model:open="createOpen">
    <DialogContent class="sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>新建账号</DialogTitle>
        <DialogDescription>显示名是这个名字在各处列表里出现的样子，建好后随时可以改；登录名建好后不再改。</DialogDescription>
      </DialogHeader>

      <div class="grid gap-4 sm:grid-cols-2">
        <div class="space-y-1.5">
          <Label for="acc-display">显示名</Label>
          <Input id="acc-display" v-model="createForm.display_name" placeholder="填一个名字或岗位名" autocomplete="off" />
        </div>
        <div class="space-y-1.5">
          <Label for="acc-username">登录名</Label>
          <Input id="acc-username" v-model="createForm.username" placeholder="字母或数字，用来登录" autocomplete="off" />
        </div>
        <div class="space-y-1.5">
          <Label for="acc-role">角色</Label>
          <Select v-model="createForm.role">
            <SelectTrigger id="acc-role" class="w-full" aria-label="选择角色">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="role in SETTINGS_ROLES" :key="role" :value="role">{{ ROLE_NAME[role] }}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div class="space-y-1.5">
          <Label for="acc-password">初始密码</Label>
          <Input id="acc-password" v-model="createForm.password" type="password" placeholder="至少 8 位" autocomplete="new-password" />
          <p v-if="createError" class="text-xs leading-[1.6] text-grade-high">{{ createError }}</p>
        </div>
        <div class="space-y-1.5 sm:col-span-2">
          <Label>所属分组（可以多选）</Label>
          <div class="flex flex-wrap gap-x-5 gap-y-2">
            <label v-for="group in groups" :key="group.id" class="flex items-center gap-2 text-sm text-foreground">
              <Checkbox
                :model-value="createForm.groupIds.includes(group.id)"
                :aria-label="`加入${group.name}`"
                @update:model-value="(value: boolean | 'indeterminate') => toggleGroup(group.id, value === true)"
              />
              {{ group.name }}
            </label>
          </div>
        </div>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="createOpen = false">取消</Button>
        <Button :disabled="!canCreate || createMutation.isPending.value" @click="submitCreate">
          {{ createMutation.isPending.value ? '正在新建…' : '新建' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 改显示名 -->
  <Dialog :open="renameTarget !== null" @update:open="(value: boolean) => { if (!value) renameTarget = null }">
    <DialogContent class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>改显示名</DialogTitle>
        <DialogDescription>显示名出现在成员表、审计记录与复核留痕里，随时可以改。</DialogDescription>
      </DialogHeader>
      <div class="space-y-1.5">
        <Label for="rename-input">显示名</Label>
        <div class="flex gap-2">
          <Input id="rename-input" v-model="renameValue" autocomplete="off" @keydown.enter="submitRename" />
          <button
            v-if="renameValue"
            type="button"
            class="shrink-0 rounded-sm p-2 text-muted-foreground hover:text-foreground"
            aria-label="清空"
            @click="renameValue = ''"
          >
            <X :size="14" :stroke-width="1.75" />
          </button>
        </div>
      </div>
      <DialogFooter>
        <Button variant="outline" @click="renameTarget = null">取消</Button>
        <Button :disabled="!renameValue.trim() || renameValue.trim() === renameTarget?.display_name || renameSaving" @click="submitRename">
          保存
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 重置密码 -->
  <Dialog :open="passwordTarget !== null" @update:open="(value: boolean) => { if (!value) passwordTarget = null }">
    <DialogContent class="sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>重置「{{ passwordTarget?.display_name }}」的密码</DialogTitle>
        <DialogDescription>设一个新密码告诉本人，登录后可以再改；不会显示旧密码。</DialogDescription>
      </DialogHeader>
      <div class="space-y-1.5">
        <Label for="password-input">新密码</Label>
        <Input id="password-input" v-model="passwordValue" type="password" placeholder="至少 8 位" autocomplete="new-password" />
        <p v-if="passwordError" class="text-xs leading-[1.6] text-grade-high">{{ passwordError }}</p>
      </div>
      <DialogFooter>
        <Button variant="outline" @click="passwordTarget = null">取消</Button>
        <Button :disabled="passwordValue.length < 8 || passwordMutation.isPending.value" @click="submitPassword">
          {{ passwordMutation.isPending.value ? '正在重置…' : '重置密码' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>

  <!-- 停用确认 -->
  <AlertDialog :open="stopTarget !== null" @update:open="(value: boolean) => { if (!value) stopTarget = null }">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>停用「{{ stopTarget?.display_name }}」的账号？</AlertDialogTitle>
        <AlertDialogDescription>
          停用后这个账号已登录的会话立即失效，无法再进入。账号和审计记录都会保留，随时可以重新启用。
        </AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel :disabled="updateMutation.isPending.value">取消</AlertDialogCancel>
        <AlertDialogAction variant="destructive" :disabled="updateMutation.isPending.value" @click="confirmStop">停用账号</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
