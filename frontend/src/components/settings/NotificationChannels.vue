<script setup lang="ts">
/**
 * 通知渠道：站内、飞书 / 企业微信 / 钉钉群机器人、Webhook、邮件 SMTP。
 *
 * 渠道是"通知从哪出去"，规则是"什么事通知谁"——两件事分开放，互不干扰。
 * 配置里的密钥类字段保存后只回掩码；每个渠道都能"发一条测试"看通不通。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Check, CircleAlert, LoaderCircle, Send } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import MiniBars from '@/components/common/MiniBars.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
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
import { Switch } from '@/components/ui/switch'
import { errorText } from '@/lib/api'
import { notificationsApi } from '@/lib/api/external'
import type { NotificationChannel } from '@/lib/types/external'

const queryClient = useQueryClient()

const channelsQuery = useQuery({
  queryKey: ['notifications', 'channels'],
  queryFn: () => notificationsApi.channels(),
  retry: false,
})

const channels = computed<NotificationChannel[]>(() => channelsQuery.data.value ?? [])
const channelStats = computed<StatBandItem[]>(() => {
  const list = channels.value
  const enabled = list.filter((channel) => channel.enabled).length
  const inApp = list.filter((channel) => channel.kind === 'in_app').length
  return [
    { label: '通知渠道', value: list.length, unit: '个', tone: 'primary' },
    { label: '已启用', value: enabled, unit: '个', tone: enabled ? 'ok' : 'muted' },
    { label: '已停用', value: list.length - enabled, unit: '个', tone: list.length - enabled ? 'suspect' : 'muted' },
    { label: '站内通知', value: inApp, unit: '个', hint: '始终开启，不可关闭' },
  ]
})

const channelBars = computed(() => {
  const list = channels.value
  return [
    { label: '已启用', value: list.filter((channel) => channel.enabled).length, tone: 'ok' as const, hint: '当前可以发送通知的渠道' },
    { label: '已停用', value: list.filter((channel) => !channel.enabled).length, tone: 'muted' as const, hint: '暂不发送通知的渠道' },
    { label: '可配置', value: list.filter((channel) => channel.kind !== 'in_app').length, tone: 'brand' as const, hint: '支持修改配置的渠道' },
  ]
})


const KIND_LABEL: Record<string, string> = {
  in_app: '站内通知',
  webhook: 'Webhook',
  bot: '群机器人',
  email: '邮件',
}

const KIND_HINT: Record<string, string> = {
  in_app: '系统内的通知列表，始终开启；外部渠道发送失败时作为兜底。',
  bot: '飞书、企业微信、钉钉的群机器人：填写机器人的 Webhook 地址。',
  webhook: '通用 Webhook：向所填地址以 POST 发送一段 JSON（含标题、正文、链接）。',
  email: 'SMTP 服务器：填写服务器、端口、账号与收件人；支持 TLS。',
}

/** 还没配的渠道给一句“怎么配”，比只显示“已停用”有用 */
const KIND_EMPTY: Record<string, string> = {
  bot: '尚未填写机器人地址。点击「配置」粘贴飞书 / 企业微信 / 钉钉群机器人的 Webhook，再打开开关。',
  webhook: '尚未填写回调地址。点击「配置」填写接收端，保存后可发送一条测试。',
  email: '尚未填写 SMTP。点击「配置」填写服务器、端口、账号、授权码与收件人。',
}

const BOT_PROVIDERS = [
  { value: 'feishu', label: '飞书' },
  { value: 'wecom', label: '企业微信' },
  { value: 'dingtalk', label: '钉钉' },
]

/* ---------------- 编辑 ---------------- */

const dialogOpen = ref(false)
const editing = ref<NotificationChannel | null>(null)
const form = ref<Record<string, string>>({})
const provider = ref('feishu')
const enabled = ref(true)

function openEdit(channel: NotificationChannel) {
  editing.value = channel
  const config = (channel.config ?? {}) as Record<string, string>
  form.value = { ...config }
  provider.value = config.provider || 'feishu'
  enabled.value = channel.enabled
  dialogOpen.value = true
}

const saveMutation = useMutation({
  mutationFn: () => {
    if (!editing.value) throw new Error('没有要保存的渠道')
    // 敏感字段留空表示不改：空串会把已有配置清掉，所以这里过滤掉
    const config: Record<string, string> = {}
    for (const [key, value] of Object.entries(form.value)) {
      if (value !== undefined && value !== null && String(value).trim() !== '') config[key] = String(value).trim()
    }
    if (editing.value.kind === 'bot') config.provider = provider.value
    return notificationsApi.updateChannel(editing.value.id, { enabled: enabled.value, config })
  },
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['notifications', 'channels'] })
    dialogOpen.value = false
    toast.success('渠道已保存；可以点「发一条测试」验证')
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

const testMutation = useMutation({
  mutationFn: (id: string) => notificationsApi.testChannel(id),
  onSuccess: (result) => {
    if (result.ok) toast.success(result.message)
    else toast.error('发送失败', { description: result.message })
  },
  onError: (error) => toast.error('测试发送失败', { description: errorText(error) }),
})

const toggleMutation = useMutation({
  mutationFn: ({ id, value }: { id: string; value: boolean }) => notificationsApi.updateChannel(id, { enabled: value }),
  onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['notifications', 'channels'] }),
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

/** 每种渠道要填哪几个字段 */
const FIELDS: Record<string, Array<{ key: string; label: string; placeholder: string; secret?: boolean; hint?: string }>> = {
  bot: [{ key: 'url', label: '机器人地址', placeholder: 'https://open.feishu.cn/open-apis/bot/v2/hook/…', secret: true, hint: '在群设置里添加机器人后复制 Webhook 地址' }],
  webhook: [{ key: 'url', label: '回调地址', placeholder: 'https://your-service/hooks/inspector', secret: true }],
  email: [
    { key: 'host', label: 'SMTP 服务器', placeholder: 'smtp.example.com' },
    { key: 'port', label: '端口', placeholder: '465' },
    { key: 'username', label: '账号', placeholder: 'notify@example.com' },
    { key: 'password', label: '密码 / 授权码', placeholder: '已配置则留空表示不改', secret: true },
    { key: 'from_addr', label: '发件人', placeholder: 'notify@example.com' },
    { key: 'to_addrs', label: '收件人', placeholder: '多个用英文逗号分隔' },
  ],
}
</script>

<template>
  <div class="space-y-4">
    <div v-if="channelsQuery.isPending.value" class="space-y-2">
      <Skeleton v-for="index in 4" :key="index" class="h-20 w-full" />
    </div>

    <template v-else>
      <StatBand :items="channelStats" />
      <div class="grid grid-cols-1 items-start gap-4 xl:grid-cols-12">
        <div class="min-w-0 xl:col-span-3">
          <div class="rounded-panel border border-border bg-card p-4 shadow-card">
            <p class="text-[13px] font-semibold text-foreground">渠道状态构成</p>
            <MiniBars class="mt-3" :rows="channelBars" />
          </div>
        </div>
        <ul class="grid min-w-0 gap-3 xl:col-span-9">
      <li
        v-for="channel in channels"
        :key="channel.id"
        class="rounded-md border border-border bg-card px-4 py-3.5"
      >
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <p class="text-[13px] font-medium text-foreground">{{ KIND_LABEL[channel.kind] ?? channel.kind_name }}</p>
              <span
                class="inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[12px]"
                :class="channel.enabled
                  ? 'border-grade-ok-border bg-grade-ok-bg text-grade-ok'
                  : 'border-border bg-muted text-muted-foreground'"
              >
                <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
                {{ channel.enabled ? '已启用' : '已停用' }}
              </span>
              <span v-if="channel.kind === 'in_app'" class="text-[12px] text-muted-foreground">不可关闭</span>
            </div>
            <p class="mt-1 text-xs leading-[1.65] text-muted-foreground">{{ KIND_HINT[channel.kind] }}</p>
            <p v-if="channel.masked" class="num mt-1 truncate text-xs text-foreground-3">{{ channel.masked }}</p>
            <p v-else-if="KIND_EMPTY[channel.kind]" class="mt-1 text-xs leading-[1.65] text-foreground-3">
              {{ KIND_EMPTY[channel.kind] }}
            </p>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            <Button variant="outline" size="xs" :disabled="testMutation.isPending.value" @click="testMutation.mutate(channel.id)">
              <LoaderCircle v-if="testMutation.isPending.value" :size="13" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
              <Send v-else :size="13" :stroke-width="1.75" aria-hidden="true" />
              发一条测试
            </Button>
            <Button v-if="channel.kind !== 'in_app'" variant="ghost" size="xs" @click="openEdit(channel)">配置</Button>
            <Switch
              v-if="channel.kind !== 'in_app'"
              :model-value="channel.enabled"
              :disabled="toggleMutation.isPending.value"
              :aria-label="`启用渠道 ${KIND_LABEL[channel.kind] ?? channel.kind}`"
              @update:model-value="(value) => toggleMutation.mutate({ id: channel.id, value: Boolean(value) })"
            />
          </div>
        </div>
      </li>
        </ul>
      </div>
    </template>

    <p class="flex items-start gap-1.5 rounded-md border border-border bg-muted/50 px-3.5 py-2.5 text-xs leading-[1.65] text-muted-foreground">
      <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
      通知正文只带对象名称与链接，不带材料原文；联网策略为「离线」时只发站内通知，不外发。
    </p>

    <!-- 配置对话框 -->
    <Dialog v-model:open="dialogOpen">
      <DialogContent class="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>配置{{ editing ? KIND_LABEL[editing.kind] ?? editing.kind_name : '通知渠道' }}</DialogTitle>
          <DialogDescription>密钥类字段保存后只显示掩码；留空表示不修改已有值。</DialogDescription>
        </DialogHeader>

        <div class="grid gap-3.5">
          <div v-if="editing?.kind === 'bot'" class="grid gap-1.5">
            <Label class="text-[13px]">平台</Label>
            <Select v-model="provider">
              <SelectTrigger class="h-10 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-for="item in BOT_PROVIDERS" :key="item.value" :value="item.value">{{ item.label }}</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div
            v-for="field in FIELDS[editing?.kind ?? ''] ?? []"
            :key="field.key"
            class="grid gap-1.5"
          >
            <Label :for="`ch-${field.key}`" class="text-[13px]">{{ field.label }}</Label>
            <Input
              :id="`ch-${field.key}`"
              v-model="form[field.key]"
              :type="field.secret ? 'password' : 'text'"
              class="h-10"
              :placeholder="field.placeholder"
              autocomplete="off"
            />
            <p v-if="field.hint" class="text-xs leading-[1.6] text-muted-foreground">{{ field.hint }}</p>
          </div>

          <label class="flex items-center justify-between gap-3 rounded-md border border-border px-3.5 py-3">
            <span class="text-[13px] font-medium text-foreground">启用这个渠道</span>
            <Switch v-model="enabled" aria-label="启用这个渠道" />
          </label>
        </div>

        <DialogFooter>
          <Button variant="outline" @click="dialogOpen = false">取消</Button>
          <Button :disabled="saveMutation.isPending.value" @click="saveMutation.mutate()">
            <LoaderCircle v-if="saveMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <Check v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
            保存
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
