<script setup lang="ts">
/**
 * 会话管理：谁在线、从哪登的、什么时候最后一次活动，可以踢掉某个会话。
 * 管理员看全部（能看到别人的登录地址与设备），其他人只看自己——这是后端按角色收窄的。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CircleAlert, LoaderCircle, MonitorSmartphone, Trash2 } from '@lucide/vue'
import { computed } from 'vue'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import MiniBars from '@/components/common/MiniBars.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { errorText } from '@/lib/api'
import { api } from '@/lib/api'

interface SessionRow {
  id: string
  user_id: string
  display_name: string
  username: string
  role: string
  ip: string | null
  user_agent: string | null
  created_at: string
  last_seen_at: string
  expires_at: string
  current: boolean
}

const queryClient = useQueryClient()

const sessionsQuery = useQuery({
  queryKey: ['auth', 'sessions'],
  queryFn: () => api<{ items: SessionRow[]; total: number; scope: 'all' | 'self' }>('/auth/sessions'),
  retry: false,
})

const sessions = computed(() => sessionsQuery.data.value?.items ?? [])
const scope = computed(() => sessionsQuery.data.value?.scope ?? 'self')

const removeMutation = useMutation({
  mutationFn: (id: string) => api<void>(`/auth/sessions/${id}`, { method: 'DELETE' }),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['auth', 'sessions'] })
    toast.success('已结束这个会话')
  },
  onError: (error) => toast.error('结束失败', { description: errorText(error) }),
})

/** 设备：从 UA 里取浏览器与系统，取不到就写“未知设备” */
function deviceOf(ua: string | null): string {
  if (!ua) return '未知设备'
  const browser = /Edg\//.test(ua)
    ? 'Edge'
    : /Chrome\//.test(ua)
      ? 'Chrome'
      : /Safari\//.test(ua) && !/Chrome/.test(ua)
        ? 'Safari'
        : /Firefox\//.test(ua)
          ? 'Firefox'
          : '浏览器'
  const os = /Windows/.test(ua)
    ? 'Windows'
    : /Macintosh|Mac OS X/.test(ua)
      ? 'macOS'
      : /Android/.test(ua)
        ? 'Android'
        : /iPhone|iPad/.test(ua)
          ? 'iOS'
          : /Linux/.test(ua)
            ? 'Linux'
            : '未知系统'
  return `${browser} · ${os}`
}

const shortTime = (iso: string): string => {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
const sessionStats = computed<StatBandItem[]>(() => {
  const list = sessions.value
  const now = Date.now()
  const recent = list.filter((row) => now - new Date(row.last_seen_at).getTime() < 24 * 3600 * 1000).length
  const people = new Set(list.map((row) => row.username)).size
  return [
    { label: '会话总数', value: list.length, unit: '个', tone: 'primary' },
    { label: '近 24 小时活跃', value: recent, unit: '个', tone: recent ? 'ok' : 'muted' },
    { label: '涉及账号', value: people, unit: '个' },
    { label: '当前设备', value: list.filter((row) => row.current).length, unit: '个' },
  ]
})

const deviceBars = computed(() => {
  const counts = new Map<string, number>()
  for (const row of sessions.value) {
    const device = deviceOf(row.user_agent)
    counts.set(device, (counts.get(device) ?? 0) + 1)
  }
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6)
    .map(([label, value]) => ({ label, value, tone: 'brand' as const, hint: `${label}：${value} 个会话` }))
})

</script>

<template>
  <div class="space-y-4">
    <p v-if="sessionsQuery.isPending.value" class="text-xs text-muted-foreground">正在读取会话…</p>

    <div v-if="sessionsQuery.isPending.value" class="space-y-2">
      <Skeleton v-for="index in 4" :key="index" class="h-12 w-full" />
    </div>

    <template v-else-if="sessions.length">
      <StatBand :items="sessionStats" />
      <div v-if="deviceBars.length" class="rounded-panel border border-border bg-card p-4 shadow-card">
        <p class="text-[13px] font-semibold text-foreground">会话设备分布</p>
        <MiniBars class="mt-3" :rows="deviceBars" />
      </div>
      <p class="flex items-start gap-1.5 text-xs leading-[1.6] text-muted-foreground">
        <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
        <template v-if="scope === 'all'">
          下面是全部在线会话。Cookie 里只存随机令牌，库里只存它的哈希，库被读走也换不出可用的登录态。
        </template>
        <template v-else>下面是你的在线会话。换设备、换浏览器各算一个；发现陌生设备可以立即结束。</template>
      </p>

      <div class="overflow-hidden rounded-md border border-border">
        <Table>
          <TableHeader>
            <TableRow class="bg-muted/50 hover:bg-muted/50">
              <TableHead class="pl-4">账号</TableHead>
              <TableHead class="w-44">设备</TableHead>
              <TableHead class="w-32">来源地址</TableHead>
              <TableHead class="w-32">最近活动</TableHead>
              <TableHead class="w-28 pr-4 text-right">操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow v-for="row in sessions" :key="row.id" class="h-14">
              <TableCell class="pl-4">
                <span class="flex items-center gap-2">
                  <span class="text-[13px] font-medium text-foreground">{{ row.display_name || row.username }}</span>
                  <span
                    v-if="row.current"
                    class="rounded-full bg-primary-soft px-1.5 py-0.5 text-[12px] text-primary"
                  >当前</span>
                </span>
                <span class="mt-0.5 block text-xs text-muted-foreground">{{ row.username }} · 登录 {{ shortTime(row.created_at) }}</span>
              </TableCell>
              <TableCell class="text-xs text-foreground">{{ deviceOf(row.user_agent) }}</TableCell>
              <TableCell class="num text-xs text-muted-foreground">{{ row.ip || '—' }}</TableCell>
              <TableCell class="num text-xs text-muted-foreground">{{ shortTime(row.last_seen_at) }}</TableCell>
              <TableCell class="pr-4 text-right">
                <Button
                  variant="ghost"
                  size="xs"
                  class="text-muted-foreground hover:text-destructive"
                  :disabled="removeMutation.isPending.value"
                  @click="removeMutation.mutate(row.id)"
                >
                  <LoaderCircle v-if="removeMutation.isPending.value" :size="13" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
                  <Trash2 v-else :size="13" :stroke-width="1.75" aria-hidden="true" />
                  结束
                </Button>
              </TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>
    </template>

    <EmptyState
      v-else
      :icon="MonitorSmartphone"
      title="没有在线会话"
      description="登录之后这里会列出会话；换设备、换浏览器各算一个。"
    />
  </div>
</template>
