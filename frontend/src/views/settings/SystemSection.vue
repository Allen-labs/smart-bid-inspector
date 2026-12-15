<script setup lang="ts">
/**
 * 系统状态：哪项可用、影响什么；最近一次备份与立即备份。
 * 技术细节放在“高级”折叠区，默认收起，写成人能看懂的话。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Bot, ChevronDown, Database, DatabaseBackup, HardDrive, RefreshCw, Search, Server } from '@lucide/vue'
import type { Component } from 'vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import ErrorNotice from '@/components/common/ErrorNotice.vue'
import MiniBars from '@/components/common/MiniBars.vue'
import Panel from '@/components/common/Panel.vue'
import StatBand, { type StatBandItem } from '@/components/common/StatBand.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import StatusPill from '@/components/common/StatusPill.vue'
import { settingsSource } from '@/lib/data/settings'
import { formatTime } from '@/lib/format'
import type { SystemItem } from '@/lib/types/settings'

const queryClient = useQueryClient()

const query = useQuery({
  queryKey: ['settings', 'system'],
  queryFn: () => settingsSource.getSystem(),
})

const board = computed(() => query.data.value ?? null)
const items = computed(() => board.value?.items ?? [])

const ICONS: Record<string, Component> = {
  database: Database,
  storage: HardDrive,
  model: Bot,
  retrieval: Search,
  backup: DatabaseBackup,
}

const advancedOpen = ref(false)

const backupMutation = useMutation({
  mutationFn: () => settingsSource.runBackup(),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['settings', 'system'] })
    void queryClient.invalidateQueries({ queryKey: ['settings', 'audit'] })
    toast.success('备份完成')
  },
  onError: () => toast.error('备份失败，请重试'),
})

/** 最近一次备份的卡片行 */
const backupItem = computed<SystemItem | undefined>(() => items.value.find((item) => item.key === 'backup'))
const systemStats = computed<StatBandItem[]>(() => {
  const list = items.value
  const ok = list.filter((item) => item.status === 'ok').length
  const degraded = list.filter((item) => item.status === 'degraded').length
  const down = list.filter((item) => item.status === 'down').length
  return [
    { label: '系统项', value: list.length, unit: '项', tone: 'primary' },
    { label: '正常', value: ok, unit: '项', tone: ok === list.length && list.length ? 'ok' : 'default' },
    { label: '需关注', value: degraded, unit: '项', tone: degraded ? 'suspect' : 'muted' },
    { label: '不可用', value: down, unit: '项', tone: down ? 'high' : 'muted' },
    { label: '最近备份', value: board.value?.last_backup_at ? formatTime(board.value.last_backup_at).slice(5, 16) : '未备份', hint: '本地备份时间' },
  ]
})

const systemBars = computed(() => {
  const list = items.value
  return [
    { label: '正常', value: list.filter((item) => item.status === 'ok').length, tone: 'ok' as const, hint: '当前可用的系统项' },
    { label: '需关注', value: list.filter((item) => item.status === 'degraded').length, tone: 'suspect' as const, hint: '部分能力受限的系统项' },
    { label: '不可用', value: list.filter((item) => item.status === 'down').length, tone: 'high' as const, hint: '当前不可用的系统项' },
  ]
})

const otherItems = computed(() => items.value.filter((item) => item.key !== 'backup'))
</script>

<template>
  <div class="space-y-5">
    <!-- 加载骨架 -->
    <template v-if="query.isPending.value">
      <div class="grid gap-4 sm:grid-cols-2 2xl:grid-cols-3">
        <Skeleton v-for="row in 5" :key="row" class="h-36 w-full rounded-panel" />
      </div>
    </template>

    <ErrorNotice v-else-if="query.error.value" :error="query.error.value" @retry="query.refetch()" />

    <template v-else-if="board">
      <StatBand :items="systemStats" />
      <div class="max-w-sm rounded-panel border border-border bg-card p-4 shadow-card">
        <p class="text-[13px] font-semibold text-foreground">系统状态构成</p>
        <MiniBars class="mt-3" :rows="systemBars" />
      </div>
      <!-- 系统各项：哪项可用、影响什么 -->
      <div class="grid gap-4 sm:grid-cols-2 2xl:grid-cols-3" aria-label="系统各项状态">
        <article
          v-for="item in otherItems"
          :key="item.key"
          class="flex flex-col rounded-panel border border-border bg-card p-5 shadow-card"
        >
          <header class="flex items-center justify-between gap-3">
            <div class="flex min-w-0 items-center gap-2.5">
              <span class="flex size-8 shrink-0 items-center justify-center rounded-sm bg-primary-soft text-primary">
                <component :is="ICONS[item.key] ?? Server" :size="16" :stroke-width="1.75" aria-hidden="true" />
              </span>
              <h3 class="truncate text-base leading-[1.35] font-semibold text-foreground">{{ item.name }}</h3>
            </div>
            <StatusPill :status="item.status" />
          </header>
          <p class="mt-3 text-[13px] leading-[1.6] text-foreground">{{ item.note }}</p>
          <p class="mt-2 text-xs leading-[1.6] text-muted-foreground">影响：{{ item.impact }}</p>
        </article>

        <!-- 备份：最近一次备份的时间与立即备份 -->
        <article v-if="backupItem" class="flex flex-col rounded-panel border border-border bg-card p-5 shadow-card">
          <header class="flex items-center justify-between gap-3">
            <div class="flex min-w-0 items-center gap-2.5">
              <span class="flex size-8 shrink-0 items-center justify-center rounded-sm bg-primary-soft text-primary">
                <DatabaseBackup :size="16" :stroke-width="1.75" aria-hidden="true" />
              </span>
              <h3 class="truncate text-base leading-[1.35] font-semibold text-foreground">{{ backupItem.name }}</h3>
            </div>
            <StatusPill :status="backupItem.status" />
          </header>
          <p class="mt-3 text-[13px] leading-[1.6] text-foreground">
            最近一次备份：
            <span class="text-foreground tabular-nums">{{ board.last_backup_at ? formatTime(board.last_backup_at) : '还没有备份' }}</span>
          </p>
          <p class="mt-2 text-xs leading-[1.6] text-muted-foreground">影响：{{ backupItem.impact }}</p>
          <div class="mt-auto border-t border-border pt-3">
            <Button size="sm" variant="outline" :disabled="backupMutation.isPending.value" @click="backupMutation.mutate()">
              <RefreshCw :size="14" :stroke-width="1.75" :class="backupMutation.isPending.value ? 'animate-spin' : ''" aria-hidden="true" />
              {{ backupMutation.isPending.value ? '正在备份…' : '立即备份' }}
            </Button>
          </div>
        </article>
      </div>

      <!-- 高级：技术细节，默认收起 -->
      <Panel flush>
        <button
          type="button"
          class="flex w-full items-center justify-between gap-3 px-5 py-3.5 text-left transition-colors duration-150 hover:bg-muted/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary"
          :aria-expanded="advancedOpen"
          aria-controls="settings-advanced"
          @click="advancedOpen = !advancedOpen"
        >
          <span class="min-w-0">
            <span class="block text-base leading-[1.35] font-semibold text-foreground">高级</span>
            <span class="mt-0.5 block text-xs text-muted-foreground">数据存放、备份策略、凭据保存这些技术细节。</span>
          </span>
          <ChevronDown
            :size="16"
            :stroke-width="1.75"
            class="shrink-0 text-muted-foreground transition-transform duration-200"
            :class="advancedOpen ? 'rotate-180' : ''"
            aria-hidden="true"
          />
        </button>
        <div v-show="advancedOpen" id="settings-advanced" class="border-t border-border px-5 py-4">
          <dl class="grid grid-cols-[140px_minmax(0,1fr)] gap-x-6 gap-y-3 text-sm">
            <template v-for="row in board.advanced" :key="row.label">
              <dt class="text-muted-foreground">{{ row.label }}</dt>
              <dd class="min-w-0 leading-[1.6] text-foreground">{{ row.value }}</dd>
            </template>
          </dl>
        </div>
      </Panel>
    </template>
  </div>
</template>
