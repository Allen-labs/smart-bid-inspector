<script setup lang="ts">
/**
 * 会话记录：助手的每一段问答都落库，换页面、重进系统都还在。
 * 左侧列会话（标题取第一句问题），点开看完整对话；工具痕迹也保留，重看时能看到当时查了什么。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { MessagesSquare, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { errorText } from '@/lib/api'
import { assistantConfigApi, type ConversationSummary } from '@/lib/api/assistantConfig'
import { TOOL_LABEL } from '@/lib/api/assistant'

const queryClient = useQueryClient()

const listQuery = useQuery({
  queryKey: ['assistant', 'conversations'],
  queryFn: () => assistantConfigApi.conversations(),
  retry: false,
})

const list = computed<ConversationSummary[]>(() => listQuery.data.value ?? [])
const selected = ref<string | null>(null)
const activeId = computed(() => selected.value ?? list.value[0]?.id ?? null)

const messagesQuery = useQuery({
  queryKey: computed(() => ['assistant', 'conversation', activeId.value ?? '']),
  queryFn: () => assistantConfigApi.conversation(activeId.value!),
  enabled: computed(() => Boolean(activeId.value)),
  retry: false,
})

const removeMutation = useMutation({
  mutationFn: (id: string) => assistantConfigApi.removeConversation(id),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['assistant', 'conversations'] })
    selected.value = null
    toast.success('已删除这段会话')
  },
  onError: (error) => toast.error('没有删除成功', { description: errorText(error) }),
})

const shortTime = (iso: string | null) => {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
</script>

<template>
  <div class="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
    <!-- 会话列表 -->
    <div class="min-w-0">
      <p class="text-xs font-medium text-muted-foreground">最近 {{ list.length }} 段会话</p>
      <div v-if="listQuery.isPending.value" class="mt-2 space-y-2">
        <Skeleton v-for="index in 4" :key="index" class="h-12 w-full" />
      </div>
      <ul v-else-if="list.length" class="mt-1.5 divide-y divide-border rounded-md border border-border">
        <li v-for="item in list" :key="item.id">
          <div
            class="flex items-start gap-2 px-3 py-2.5 transition-colors"
            :class="item.id === activeId ? 'bg-primary-soft/60' : 'hover:bg-muted/60'"
          >
            <button type="button" class="min-w-0 flex-1 text-left" @click="selected = item.id">
              <p class="truncate text-[13px] font-medium text-foreground" :title="item.title">{{ item.title }}</p>
              <p class="mt-0.5 text-xs text-muted-foreground">
                {{ item.message_count }} 条 · {{ shortTime(item.updated_at) }}
              </p>
            </button>
            <Button
              variant="ghost"
              size="xs"
              class="shrink-0 text-muted-foreground hover:text-destructive"
              :aria-label="`删除会话：${item.title}`"
              @click="removeMutation.mutate(item.id)"
            >
              <Trash2 :size="12" :stroke-width="1.75" aria-hidden="true" />
            </Button>
          </div>
        </li>
      </ul>
      <div v-else class="mt-2 rounded-md border border-dashed border-border px-4 py-6 text-center">
        <MessagesSquare :size="18" :stroke-width="1.6" class="mx-auto text-muted-foreground" aria-hidden="true" />
        <p class="mt-2 text-[13px] text-muted-foreground">还没有会话。在右下角的助手问过问题后，这里会有记录。</p>
      </div>
    </div>

    <!-- 对话内容 -->
    <div class="min-w-0">
      <div v-if="messagesQuery.isPending.value" class="space-y-2">
        <Skeleton v-for="index in 4" :key="index" class="h-14 w-full" />
      </div>
      <div v-else-if="messagesQuery.data.value?.length" class="max-h-[520px] space-y-3 overflow-y-auto rounded-md border border-border bg-card px-4 py-3">
        <div
          v-for="(message, index) in messagesQuery.data.value"
          :key="index"
          class="flex flex-col gap-1"
          :class="message.role === 'user' ? 'items-end' : 'items-start'"
        >
          <p
            class="max-w-[85%] rounded-lg px-3 py-2 text-[13px] leading-[1.7] whitespace-pre-wrap"
            :class="message.role === 'user' ? 'bg-primary text-primary-foreground' : 'bg-muted text-foreground'"
          >{{ message.text }}</p>
          <p v-if="message.tools.length" class="text-[12px] text-foreground-3">
            查了
            <span v-for="tool in message.tools" :key="tool.tool" class="ml-1">
              {{ TOOL_LABEL[tool.tool] ?? tool.tool }} {{ tool.items }} 条
            </span>
          </p>
        </div>
      </div>
      <div v-else class="rounded-md border border-dashed border-border px-6 py-10 text-center">
        <p class="text-[13px] text-muted-foreground">选左边一段会话看完整对话。</p>
      </div>
    </div>
  </div>
</template>
