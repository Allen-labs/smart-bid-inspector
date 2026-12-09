<script setup lang="ts">
/**
 * 通知：本期只保留站内通知一种渠道。
 * 一张表说清什么事通知谁，用开关切换；通知正文只带对象名称与链接，不带材料原文。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { BellRing } from '@lucide/vue'
import { computed } from 'vue'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import NotificationChannels from '@/components/settings/NotificationChannels.vue'
import { settingsSource } from '@/lib/data/settings'

const queryClient = useQueryClient()

const query = useQuery({
  queryKey: ['settings', 'notifications'],
  queryFn: () => settingsSource.getNotifications(),
})

const rules = computed(() => query.data.value ?? [])
const enabledCount = computed(() => rules.value.filter((rule) => rule.enabled).length)

const mutation = useMutation({
  mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => settingsSource.setNotification(id, enabled),
  onSuccess: (_result, input) => {
    void queryClient.invalidateQueries({ queryKey: ['settings', 'notifications'] })
    toast.success(input.enabled ? '站内通知已打开' : '站内通知已关闭')
  },
  onError: () => toast.error('没有保存成功，请重试'),
})
</script>

<template>
  <div class="space-y-5">
    <!-- 渠道：通知从哪出去 -->
    <Panel title="通知渠道" description="站内通知始终开启；飞书、企业微信、钉钉群机器人、Webhook 与邮件按需接入，配好可以发一条测试">
      <NotificationChannels />
    </Panel>

    <!-- 加载骨架 -->
    <div v-if="query.isPending.value" class="panel p-5 space-y-3">
      <Skeleton class="h-6 w-48" />
      <Skeleton v-for="row in 6" :key="row" class="h-11 w-full" />
    </div>

    <ErrorNotice v-else-if="query.error.value" :error="query.error.value" @retry="query.refetch()" />

    <Panel
      v-else-if="rules.length"
      title="站内通知"
      :description="`已打开 ${enabledCount} / ${rules.length} 条。通知进入系统内的通知列表，正文只带对象名称与链接，不带材料原文。`"
      flush
    >
      <Table>
        <TableHeader>
          <TableRow class="bg-muted/50 hover:bg-muted/50">
            <TableHead scope="col" class="w-72 pl-5">什么事</TableHead>
            <TableHead scope="col" class="w-64">通知谁</TableHead>
            <TableHead scope="col" class="min-w-[280px]">说明</TableHead>
            <TableHead scope="col" class="w-32 pr-5 text-right">站内通知</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow v-for="rule in rules" :key="rule.id" class="h-14 transition-colors duration-150 hover:bg-muted/60">
            <TableCell class="pl-5 align-top">
              <p class="text-[13px] font-medium text-foreground">{{ rule.event }}</p>
            </TableCell>
            <TableCell class="align-top text-[13px] text-foreground">{{ rule.audience }}</TableCell>
            <TableCell class="align-top text-xs leading-[1.6] text-muted-foreground">{{ rule.detail }}</TableCell>
            <TableCell class="pr-5 text-right align-top">
              <label class="flex items-center justify-end gap-2 text-xs text-muted-foreground">
                <Switch
                  :model-value="rule.enabled"
                  :disabled="mutation.isPending.value"
                  :aria-label="`站内通知：${rule.event}`"
                  @update:model-value="(value: boolean) => mutation.mutate({ id: rule.id, enabled: value })"
                />
                {{ rule.enabled ? '开' : '关' }}
              </label>
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </Panel>

    <div v-else class="panel">
      <EmptyState :icon="BellRing" title="还没有通知规则" description="分析完成、发现重点核查的关联组这类事情发生时提醒谁，先在这里定下来。" />
    </div>
  </div>
</template>
