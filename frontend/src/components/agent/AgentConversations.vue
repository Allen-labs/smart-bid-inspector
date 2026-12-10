<script setup lang="ts">
/**
 * 会话记录：助手的每一段问答都落库，换页面、重进系统都还在。
 * 左侧列会话（标题取第一句问题），点开看完整对话；工具痕迹也保留，重看时能看到当时查了什么。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { MessagesSquare, Trash2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Button } from '@/components/ui/button'
import { Pagination } from '@/components/ui/pagination'
import { Skeleton } from '@/components/ui/skeleton'
import { errorText } from '@/lib/api'
import { assistantConfigApi, type ConversationSummary } from '@/lib/api/assistantConfig'
import { TOOL_LABEL } from '@/lib/api/assistant'
import { plainText } from '@/lib/chatText'

const queryClient = useQueryClient()

const PAGE_SIZE = 12
const page = ref(1)

const listQuery = useQuery({
  queryKey: computed(() => ['assistant', 'conversations', page.value]),
  queryFn: () => assistantConfigApi.conversations(page.value, PAGE_SIZE),
  retry: false,
})

const list = computed<ConversationSummary[]>(() => listQuery.data.value?.items ?? [])
const total = computed(() => listQuery.data.value?.total ?? 0)
watch(page, () => {
  selected.value = null
})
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
    toast.success('已删除该会话')
  },
  onError: (error) => toast.error('删除失败', { description: errorText(error) }),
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
      <p class="text-xs font-medium text-muted-foreground">会话记录 <span class="num">{{ total }}</span> 段</p>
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
        <p class="mt-2 text-[13px] text-muted-foreground">暂无会话记录。点右下角的助手提问后，记录会显示在这里。</p>
      </div>
      <Pagination v-if="total > PAGE_SIZE" :page="page" :page-size="PAGE_SIZE" :total="total" class="mt-3 text-xs" @change="(value) => (page = value)" />
    </div>

    <!-- 对话内容 -->
    <div class="min-w-0">
      <!-- 一段会话都没有：右边只说一句去哪提问，不挂永远转不完的骨架 -->
      <div v-if="!listQuery.isPending.value && !list.length" class="flex h-full min-h-[220px] items-center justify-center rounded-md border border-dashed border-border px-6 text-center">
        <p class="max-w-[360px] text-[13px] leading-[1.7] text-muted-foreground">
          会话只保存提问与回答的原文，点右下角的助手即可发起提问。
        </p>
      </div>
      <div v-else-if="messagesQuery.isPending.value" class="space-y-2">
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
          >{{ message.role === 'user' ? message.text : plainText(message.text) }}</p>
          <p v-if="message.tools.length" class="text-[12px] text-foreground-3">
            查了
            <span v-for="tool in message.tools" :key="tool.tool" class="ml-1">
              {{ TOOL_LABEL[tool.tool] ?? tool.tool }} {{ tool.items }} 条
            </span>
          </p>
        </div>
      </div>
      <div v-else class="rounded-md border border-dashed border-border px-6 py-10 text-center">
        <p class="text-[13px] text-muted-foreground">从左侧选择一段会话查看完整对话。</p>
      </div>
    </div>
  </div>
</template>
