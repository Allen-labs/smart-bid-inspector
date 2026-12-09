<script setup lang="ts">
/**
 * MCP 服务：助手的外部工具接入点。
 *
 * 按 MCP 规范的 HTTP 传输对接：填服务地址与鉴权头，点「探测」会真的发 initialize 与 tools/list，
 * 列出该服务提供的工具。工具列出来后可以逐个开关——关掉的工具不会提供给模型。
 * 鉴权头只存密文，界面只显示“已配置”。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CircleAlert, LoaderCircle, Plug, Plus, RefreshCw, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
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
import { Switch } from '@/components/ui/switch'
import { errorText } from '@/lib/api'
import { assistantConfigApi, type McpServer } from '@/lib/api/assistantConfig'

const props = defineProps<{ canConfigure: boolean }>()
const queryClient = useQueryClient()

const serversQuery = useQuery({
  queryKey: ['assistant', 'mcp'],
  queryFn: () => assistantConfigApi.servers(),
  retry: false,
})

const servers = computed<McpServer[]>(() => serversQuery.data.value ?? [])

const dialogOpen = ref(false)
const editing = ref<McpServer | null>(null)
const form = ref({ name: '', url: '', auth: '', enabled: true })

function openNew() {
  editing.value = null
  form.value = { name: '', url: '', auth: '', enabled: true }
  dialogOpen.value = true
}

function openEdit(server: McpServer) {
  editing.value = server
  form.value = { name: server.name, url: server.url, auth: '', enabled: server.enabled }
  dialogOpen.value = true
}

const saveMutation = useMutation({
  mutationFn: () =>
    assistantConfigApi.saveServer({
      ...(editing.value ? { id: editing.value.id } : {}),
      name: form.value.name.trim(),
      url: form.value.url.trim(),
      enabled: form.value.enabled,
      // 留空表示不改已有的鉴权头
      ...(form.value.auth.trim() ? { auth_header: form.value.auth.trim() } : {}),
    }),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['assistant', 'mcp'] })
    dialogOpen.value = false
    toast.success('MCP 服务已保存；点「探测」看能不能连上、有哪些工具')
  },
  onError: (error) => toast.error('没有保存成功', { description: errorText(error) }),
})

const probeMutation = useMutation({
  mutationFn: (id: string) => assistantConfigApi.probeServer(id),
  onSuccess: (result) => {
    void queryClient.invalidateQueries({ queryKey: ['assistant', 'mcp'] })
    if (result.ok) toast.success(result.message, { description: `${result.latency_ms} 毫秒` })
    else toast.error('没有连上', { description: result.message })
  },
  onError: (error) => toast.error('探测失败', { description: errorText(error) }),
})

const removeMutation = useMutation({
  mutationFn: (id: string) => assistantConfigApi.removeServer(id),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['assistant', 'mcp'] })
    toast.success('已删除这个 MCP 服务')
  },
  onError: (error) => toast.error('没有删除成功', { description: errorText(error) }),
})
</script>

<template>
  <div class="grid gap-4">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <p class="max-w-[640px] text-[13px] leading-[1.7] text-muted-foreground">
        MCP 是“模型上下文协议”：把外部工具服务接进来，助手就能在回答时调用它们。
        填地址与鉴权头后点「探测」，会真的连一次并列工具——列出来的工具才算接上了。
      </p>
      <Button v-if="canConfigure" size="sm" variant="outline" @click="openNew">
        <Plus :size="14" :stroke-width="1.75" aria-hidden="true" />
        添加服务
      </Button>
    </div>

    <div v-if="serversQuery.isPending.value" class="space-y-2">
      <div v-for="index in 2" :key="index" class="h-24 animate-pulse rounded-md bg-muted" />
    </div>

    <article v-for="server in servers" v-else :key="server.id" class="rounded-md border border-border bg-card">
      <header class="flex flex-wrap items-start justify-between gap-3 px-4 py-3.5">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <Plug :size="14" :stroke-width="1.75" class="text-primary" aria-hidden="true" />
            <p class="text-[13px] font-medium text-foreground">{{ server.name }}</p>
            <span
              class="inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[12px]"
              :class="server.status === 'ok'
                ? 'border-grade-ok-border bg-grade-ok-bg text-grade-ok'
                : server.status === 'failed'
                  ? 'border-grade-high-border bg-grade-high-bg text-grade-high'
                  : 'border-border bg-muted text-muted-foreground'"
            >
              {{ server.status === 'ok' ? '连通' : server.status === 'failed' ? '连不上' : '未探测' }}
            </span>
            <span v-if="server.has_auth" class="rounded-full bg-muted px-1.5 py-0.5 text-[12px] text-muted-foreground">已配鉴权</span>
          </div>
          <p class="num mt-1 truncate text-xs text-muted-foreground" :title="server.url">{{ server.url }}</p>
          <p v-if="server.status_detail" class="mt-1 text-xs leading-[1.6] text-foreground-3">{{ server.status_detail }}</p>
        </div>
        <div class="flex shrink-0 items-center gap-1">
          <Button variant="outline" size="xs" :disabled="probeMutation.isPending.value" @click="probeMutation.mutate(server.id)">
            <LoaderCircle v-if="probeMutation.isPending.value" :size="13" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <RefreshCw v-else :size="13" :stroke-width="1.75" aria-hidden="true" />
            探测
          </Button>
          <Button v-if="canConfigure" variant="ghost" size="xs" @click="openEdit(server)">编辑</Button>
          <Button
            v-if="canConfigure"
            variant="ghost"
            size="xs"
            class="text-muted-foreground hover:text-destructive"
            :disabled="removeMutation.isPending.value"
            @click="removeMutation.mutate(server.id)"
          >
            <Trash2 :size="13" :stroke-width="1.75" aria-hidden="true" />
          </Button>
        </div>
      </header>

      <div v-if="server.tools.length" class="border-t border-border px-4 py-3">
        <p class="text-xs font-medium text-muted-foreground">这个服务提供 {{ server.tools.length }} 个工具</p>
        <ul class="mt-2 grid gap-2 sm:grid-cols-2">
          <li v-for="tool in server.tools" :key="tool.name" class="flex items-start justify-between gap-2 rounded-sm bg-muted/50 px-2.5 py-2">
            <div class="min-w-0">
              <p class="truncate text-[13px] font-medium text-foreground">{{ tool.name }}</p>
              <p v-if="tool.description" class="mt-0.5 line-clamp-2 text-xs leading-[1.6] text-muted-foreground">{{ tool.description }}</p>
            </div>
            <Switch :model-value="tool.enabled !== false" disabled class="mt-0.5 shrink-0" :aria-label="`工具 ${tool.name}`" />
          </li>
        </ul>
      </div>
    </article>

    <div v-if="!servers.length && !serversQuery.isPending.value" class="rounded-md border border-dashed border-border px-6 py-8 text-center">
      <Plug :size="20" :stroke-width="1.6" class="mx-auto text-muted-foreground" aria-hidden="true" />
      <p class="mt-2.5 text-[13px] font-medium text-foreground">还没有接 MCP 服务</p>
      <p class="mt-1 max-w-[420px] mx-auto text-xs leading-[1.6] text-muted-foreground">
        接上一个之后，助手就能调用它提供的工具；工具清单由服务端自己声明，这里只负责连与列。
      </p>
    </div>

    <!-- 添加 / 编辑 -->
    <Dialog v-model:open="dialogOpen">
      <DialogContent class="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle>{{ editing ? '编辑 MCP 服务' : '添加 MCP 服务' }}</DialogTitle>
          <DialogDescription>地址是 MCP 的 HTTP 端点（JSON-RPC）。鉴权头按服务要求填，如 Bearer 令牌。</DialogDescription>
        </DialogHeader>
        <div class="grid gap-3.5">
          <div class="grid gap-1.5">
            <Label for="mcp-name" class="text-[13px]">名称</Label>
            <Input id="mcp-name" v-model="form.name" class="h-10" placeholder="如：裁判文书检索服务" />
          </div>
          <div class="grid gap-1.5">
            <Label for="mcp-url" class="text-[13px]">服务地址</Label>
            <Input id="mcp-url" v-model="form.url" class="h-10" placeholder="https://tools.example.com/mcp" />
          </div>
          <div class="grid gap-1.5">
            <Label for="mcp-auth" class="text-[13px]">
              鉴权头
              <span class="font-normal text-muted-foreground">（{{ editing?.has_auth ? '已配置，留空不改' : '没有可以不填' }}）</span>
            </Label>
            <Input id="mcp-auth" v-model="form.auth" type="password" class="h-10" placeholder="Bearer eyJhbGciOi…" autocomplete="new-password" />
            <p class="flex items-start gap-1.5 text-xs leading-[1.6] text-muted-foreground">
              <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
              加密保存，之后只显示“已配置”；响应里不含原文。
            </p>
          </div>
          <label class="flex items-center justify-between gap-3 rounded-md border border-border px-3.5 py-3">
            <span class="text-[13px] font-medium text-foreground">启用这个服务</span>
            <Switch v-model="form.enabled" aria-label="启用这个服务" />
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="dialogOpen = false">取消</Button>
          <Button :disabled="!form.name.trim() || !form.url.trim() || saveMutation.isPending.value" @click="saveMutation.mutate()">
            <LoaderCircle v-if="saveMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            保存
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
