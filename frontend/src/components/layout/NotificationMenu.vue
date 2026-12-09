<script setup lang="ts">
/**
 * 通知：顶栏铃铛点开的浮层，列出站内通知。
 * 数据来自 GET /api/notifications；没有通知时如实说“没有新通知”，并讲清什么情况下会来通知。
 * 点一条标已读并跳到它指的对象；底部“全部标为已读”一次清空未读；右下角去通知设置。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Bell, BellOff, CheckCheck, Settings2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { notificationsApi } from '@/lib/api/external'
import { formatTime } from '@/lib/format'
import type { Notification } from '@/lib/types/external'

const router = useRouter()
const queryClient = useQueryClient()
const open = ref(false)

const listQuery = useQuery({
  queryKey: ['notifications', 'list'],
  queryFn: () => notificationsApi.list(false, 1),
  retry: false,
})

const notifications = computed<Notification[]>(() => listQuery.data.value?.items ?? [])
const unread = computed(() => notifications.value.filter((item) => !item.read_at).length)

const readMutation = useMutation({
  mutationFn: (body: { ids: string[] } | { all: boolean }) => notificationsApi.markRead(body),
  onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['notifications'] }),
})

/** 单条：标已读再跳；没有链接的（比如系统状态）只标已读 */
function openItem(item: Notification) {
  if (!item.read_at) readMutation.mutate({ ids: [item.id] })
  open.value = false
  if (item.link) void router.push(item.link)
}

function markAll() {
  if (!unread.value) return
  readMutation.mutate({ all: true })
}

function goSettings() {
  open.value = false
  void router.push('/settings/notifications')
}
</script>

<template>
  <DropdownMenu v-model:open="open">
    <DropdownMenuTrigger as-child>
      <Button variant="ghost" size="icon-sm" aria-label="通知" title="通知" class="relative">
        <Bell :size="16" :stroke-width="1.75" />
        <span
          v-if="unread"
          class="absolute -top-0.5 -right-0.5 flex min-w-[15px] items-center justify-center rounded-full bg-grade-high-solid px-1 text-[10px] leading-[15px] font-semibold text-white"
          :aria-label="`${unread} 条未读`"
        >
          {{ unread > 9 ? '9+' : unread }}
        </span>
      </Button>
    </DropdownMenuTrigger>

    <DropdownMenuContent align="end" class="w-[380px] p-0">
      <header class="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
        <div class="min-w-0">
          <p class="text-[13px] font-semibold text-foreground">通知</p>
          <p class="mt-0.5 text-xs text-muted-foreground">{{ unread ? `${unread} 条未读` : '都读过了' }}</p>
        </div>
        <Button v-if="unread" variant="ghost" size="xs" :disabled="readMutation.isPending.value" @click.stop="markAll">
          <CheckCheck :size="13" :stroke-width="1.75" aria-hidden="true" />
          全部已读
        </Button>
      </header>

      <div v-if="listQuery.isPending.value" class="px-4 py-6 text-center text-xs text-muted-foreground">正在读取…</div>

      <div v-else-if="!notifications.length" class="flex flex-col items-center px-6 py-7 text-center">
        <BellOff :size="20" :stroke-width="1.6" class="text-muted-foreground" aria-hidden="true" />
        <p class="mt-2.5 text-[13px] font-medium text-foreground">没有新通知</p>
        <p class="mt-1 max-w-[270px] text-xs leading-[1.6] text-muted-foreground">
          分析完成、出现重点核查的关联组、有人复核了你提的线索，会在这里提醒。
        </p>
      </div>

      <ul v-else class="max-h-[360px] divide-y divide-border overflow-y-auto">
        <li v-for="item in notifications" :key="item.id">
          <button
            type="button"
            class="flex w-full items-start gap-2.5 px-4 py-3 text-left transition-colors duration-150 hover:bg-muted/60"
            @click="openItem(item)"
          >
            <span
              class="mt-1.5 size-1.5 shrink-0 rounded-full"
              :class="item.read_at ? 'bg-transparent' : 'bg-grade-high-solid'"
              aria-hidden="true"
            />
            <span class="min-w-0 flex-1">
              <span class="block text-[13px] font-medium text-foreground">{{ item.title }}</span>
              <span class="mt-0.5 line-clamp-2 block text-xs leading-[1.6] text-muted-foreground">{{ item.body }}</span>
              <span class="mt-1 block text-xs text-foreground-3">{{ formatTime(item.created_at) }}</span>
            </span>
          </button>
        </li>
      </ul>

      <footer class="flex items-center justify-between gap-2 border-t border-border px-3 py-2">
        <button
          type="button"
          class="inline-flex items-center gap-1 rounded-sm px-1.5 py-1 text-xs text-muted-foreground transition-colors hover:text-foreground"
          @click="goSettings"
        >
          <Settings2 :size="13" :stroke-width="1.75" aria-hidden="true" />
          通知设置
        </button>
        <span class="text-xs text-foreground-3">只保留最近 20 条</span>
      </footer>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
