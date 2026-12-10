<script setup lang="ts">
/**
 * 凭据配置：给一个需要凭据的检索源录入密钥，保存后只显示掩码。
 * 明文只在提交时出现一次，界面与接口都不回传明文；保存、删除、试连都留审计。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { KeyRound, PlugZap, ShieldCheck, Trash2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { retrievalSourceApi } from '@/lib/data'
import { formatTime } from '@/lib/format'
import type { CredentialInput, RetrievalCredential, RetrievalSource } from '@/lib/types/agent'

const props = defineProps<{ open: boolean; source: RetrievalSource | null; canConfigure: boolean }>()
const emit = defineEmits<{ 'update:open': [value: boolean] }>()

const queryClient = useQueryClient()

const credentialsQuery = useQuery({
  queryKey: computed(() => ['retrieval', 'credentials', props.source?.id ?? '']),
  queryFn: () => retrievalSourceApi.listCredentials(props.source!.id),
  enabled: computed(() => Boolean(props.source?.id) && props.open),
})

const credentials = computed(() => credentialsQuery.data.value ?? [])

const KIND_LABEL: Record<'api_key' | 'account', string> = {
  api_key: 'API 密钥',
  account: '账号密码',
}

const STATUS: Record<RetrievalCredential['status'], { label: string; tone: string }> = {
  active: { label: '有效', tone: 'text-grade-ok' },
  expiring: { label: '即将到期', tone: 'text-grade-suspect' },
  expired: { label: '已过期', tone: 'text-grade-high' },
}

/* ---------------- 录入 ---------------- */

const form = ref<CredentialInput>({ source_id: '', label: '', kind: 'api_key', username: '', secret: '', expires_at: null })
const expiry = ref('')

watch(
  () => props.source?.id,
  (id) => {
    form.value = { source_id: id ?? '', label: '', kind: 'api_key', username: '', secret: '', expires_at: null }
    expiry.value = ''
  },
  { immediate: true },
)

const canSave = computed(
  () =>
    Boolean(form.value.label.trim()) &&
    form.value.secret.trim().length >= 8 &&
    // 账号型必须填用户名；API 密钥型不需要
    (form.value.kind !== 'account' || Boolean((form.value.username ?? '').trim())),
)

const saveMutation = useMutation({
  mutationFn: () =>
    retrievalSourceApi.saveCredential({
      ...form.value,
      label: form.value.label.trim(),
      secret: form.value.secret.trim(),
      expires_at: expiry.value ? `${expiry.value}T23:59:59+08:00` : null,
    }),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['retrieval', 'credentials'] })
    void queryClient.invalidateQueries({ queryKey: ['retrieval', 'platform'] })
    form.value = { ...form.value, label: '', username: '', secret: '' }
    expiry.value = ''
    toast.success('凭据已保存；界面上只显示掩码')
  },
  onError: () => toast.error('凭据没有保存成功，请重试'),
})

const removeMutation = useMutation({
  mutationFn: (id: string) => retrievalSourceApi.removeCredential(id),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['retrieval', 'credentials'] })
    toast.success('已删除这条凭据')
  },
})

const testMutation = useMutation({
  mutationFn: (id: string) => retrievalSourceApi.testCredential(id),
  onSuccess: (result) => {
    void queryClient.invalidateQueries({ queryKey: ['retrieval', 'credentials'] })
    if (result.ok) toast.success(result.message)
    else toast.error(result.message)
  },
})
</script>

<template>
  <Dialog :open="open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-[620px]">
      <DialogHeader>
        <DialogTitle>凭据 · {{ source?.name }}</DialogTitle>
        <DialogDescription>
          这个检索源要凭据才能自动取数。密钥加密保存，保存后界面只显示末四位；每次保存、删除、试连都会记进审计。
        </DialogDescription>
      </DialogHeader>

      <!-- 已保存的凭据 -->
      <section class="mt-1">
        <h3 class="text-[13px] font-medium text-foreground">已保存的凭据</h3>
        <div v-if="credentialsQuery.isPending.value" class="mt-2 space-y-2">
          <Skeleton class="h-14 w-full" />
        </div>
        <div v-else-if="!credentials.length" class="mt-2 rounded-md border border-dashed border-border px-4 py-5 text-center">
          <KeyRound :size="18" :stroke-width="1.75" class="mx-auto text-muted-foreground" aria-hidden="true" />
          <p class="mt-2 text-[13px] text-muted-foreground">还没有凭据。录入后这个检索源就能自动取数。</p>
        </div>
        <ul v-else class="mt-2 divide-y divide-border rounded-md border border-border">
          <li v-for="item in credentials" :key="item.id" class="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-3">
            <div class="min-w-0 flex-1">
              <p class="truncate text-[13px] font-medium text-foreground">{{ item.label }}</p>
              <p class="mt-0.5 text-[12px] text-muted-foreground">
                {{ KIND_LABEL[(item.kind ?? 'api_key') as 'api_key' | 'account'] }}
                <template v-if="item.username"> · 账号 <span class="text-foreground">{{ item.username }}</span></template>
                · <span class="num">{{ item.masked }}</span>
                <template v-if="item.expires_at"> · 到期 {{ formatTime(item.expires_at, false) }}</template>
                <template v-else> · 不限期</template>
              </p>
              <p class="mt-0.5 text-[12px] text-foreground-3">
                {{ item.created_by && item.created_by !== '—' ? `由 ${item.created_by} 于 ${formatTime(item.created_at, false)} 录入` : `于 ${formatTime(item.created_at, false)} 录入` }}
                <template v-if="item.last_used_at"> · 最近使用 {{ formatTime(item.last_used_at) }}</template>
              </p>
            </div>
            <span class="inline-flex items-center gap-1.5 text-[12px] font-medium" :class="STATUS[item.status].tone">
              <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
              {{ STATUS[item.status].label }}
            </span>
            <div class="flex items-center gap-1">
              <Button variant="ghost" size="xs" :disabled="testMutation.isPending.value" @click="testMutation.mutate(item.id)">
                <PlugZap :size="13" :stroke-width="1.75" aria-hidden="true" />
                试连
              </Button>
              <Button
                v-if="canConfigure"
                variant="ghost"
                size="xs"
                class="text-muted-foreground hover:text-destructive"
                @click="removeMutation.mutate(item.id)"
              >
                <Trash2 :size="13" :stroke-width="1.75" aria-hidden="true" />
                删除
              </Button>
            </div>
          </li>
        </ul>
      </section>

      <!-- 新录入 -->
      <section v-if="canConfigure" class="mt-4 border-t border-border pt-4">
        <h3 class="text-[13px] font-medium text-foreground">录入新凭据</h3>
        <div class="mt-3 grid gap-3">
          <div class="grid gap-1.5">
            <Label for="cred-label" class="text-[13px]">名称</Label>
            <Input id="cred-label" v-model="form.label" placeholder="如：2027 年度工商登记接口密钥" class="h-10" />
          </div>
          <div class="grid gap-3 sm:grid-cols-2">
            <div class="grid gap-1.5">
              <Label class="text-[13px]">类型</Label>
              <Select v-model="form.kind">
                <SelectTrigger class="h-10 w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem v-for="(label, value) in KIND_LABEL" :key="value" :value="value">{{ label }}</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div class="grid gap-1.5">
              <Label for="cred-expiry" class="text-[13px]">到期日（可以不填）</Label>
              <Input id="cred-expiry" v-model="expiry" type="date" class="h-10" />
            </div>
          </div>
          <!-- 账号型的用户名：明文保存，方便确认配的是哪个账号 -->
          <div v-if="form.kind === 'account'" class="grid gap-1.5">
            <Label for="cred-username" class="text-[13px]">用户名</Label>
            <Input id="cred-username" :model-value="form.username ?? ''" placeholder="接口或平台的登录账号" class="h-10" autocomplete="off" @update:model-value="(value) => (form.username = String(value))" />
          </div>
          <div class="grid gap-1.5">
            <Label for="cred-secret" class="text-[13px]">{{ form.kind === 'account' ? '密码' : '密钥' }}</Label>
            <Input
              id="cred-secret"
              v-model="form.secret"
              type="password"
              :placeholder="form.kind === 'account' ? '粘贴密码；保存后只显示末四位' : '粘贴密钥；保存后只显示末四位'"
              class="h-10"
              autocomplete="new-password"
            />
            <p class="flex items-start gap-1.5 text-[12px] leading-[1.6] text-muted-foreground">
              <ShieldCheck :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
              密钥加密后保存在本机数据库，不上传到任何外部服务；界面上不会回显明文。
            </p>
          </div>
        </div>
      </section>

      <DialogFooter class="mt-4">
        <Button variant="outline" @click="emit('update:open', false)">关闭</Button>
        <Button v-if="canConfigure" :disabled="!canSave || saveMutation.isPending.value" @click="saveMutation.mutate()">
          {{ saveMutation.isPending.value ? '正在保存…' : '保存凭据' }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
