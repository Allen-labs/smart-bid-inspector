<script setup lang="ts">
/**
 * 已导入的文档：知识库里由文件导入的原文，按集合分组列出。
 * 每一条都能打开原文核对、也能删除（删除只影响检索，不影响已经出过的结论）。
 * 导入入口在页面右上角「导入知识」，导入成功后会出现在这里——这是导入的闭环终点。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { FileText, FolderOpen, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { useDocumentViewer } from '@/components/viewer/useDocumentViewer'
import { errorText } from '@/lib/api'
import { kbApi } from '@/lib/api/knowledge'
import type { KbDocument } from '@/lib/types/knowledge'

const COLLECTION_LABEL: Record<string, string> = {
  regulation: '法规',
  rule: '规则',
  standard: '标准',
  example: '范例',
  case: '案例',
  term: '术语',
}

const queryClient = useQueryClient()
const viewer = useDocumentViewer()

const collection = ref('')
const keyword = ref('')

const documentsQuery = useQuery({
  queryKey: ['knowledge', 'documents', collection],
  queryFn: () => kbApi.documents(collection.value || 'rule', 1, 100),
  retry: false,
})

const documents = computed<KbDocument[]>(() => documentsQuery.data.value?.items ?? [])
const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return documents.value
  return documents.value.filter((doc) => doc.title.toLowerCase().includes(q) || (doc.source ?? '').toLowerCase().includes(q))
})

/**
 * 出处要不要给人看：规则种子这类条目的出处是领域包里的文件路径，
 * 摆在正文里就是一串技术路径；路径形状的不显示，人工写的人类出处照常显示。
 */
function humanSource(source: string | null): string {
  if (!source) return ''
  if (/[\\/]/.test(source) || /^https?:/i.test(source)) return ''
  return source
}

/**
 * 打开原文：
 * - 有原件的（导入的文件）→ 阅读器按 url 打开，按扩展名渲染 PDF / Word / Excel；
 * - 没有原件的（规则种子这类只有分段）→ 打开一个只读弹窗，把分段正文拼起来显示。
 *   不能拿标题当文件名去开：标题没有扩展名，阅读器认不出格式，只会报“暂不支持预览”。
 */
const textDoc = ref<{ title: string; text: string; source: string | null } | null>(null)
const textOpen = ref(false)
const textLoading = ref(false)

async function openOriginal(doc: KbDocument) {
  textLoading.value = true
  try {
    const detail = await kbApi.content(doc.id)
    if (detail.has_original) {
      viewer.show({
        documentId: doc.id,
        url: kbApi.fileUrl(doc.id),
        title: doc.title,
        fileName: doc.title,
        mime: 'application/pdf',
      })
      return
    }
    textDoc.value = { title: detail.title, text: detail.text, source: detail.source }
    textOpen.value = true
  } catch (error) {
    toast.error('打不开这条知识的内容', { description: errorText(error) })
  } finally {
    textLoading.value = false
  }
}

const removeMutation = useMutation({
  mutationFn: (id: string) => kbApi.remove(id),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['knowledge', 'documents'] })
    toast.success('已从知识库删除；已出过的结论不受影响')
  },
  onError: (error) => toast.error('没有删除成功', { description: errorText(error) }),
})

const collectionOptions = [
  { value: '', label: '全部' },
  ...Object.entries(COLLECTION_LABEL).map(([value, label]) => ({ value, label })),
]
</script>

<template>
  <div class="space-y-4">
    <!-- 筛选 -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="inline-flex flex-wrap rounded-sm border border-border bg-muted/40 p-0.5">
        <button
          v-for="item in collectionOptions"
          :key="item.value"
          type="button"
          class="rounded-sm px-3 py-1.5 text-xs font-medium transition-colors"
          :class="collection === item.value ? 'bg-card text-primary shadow-card' : 'text-muted-foreground hover:text-foreground'"
          @click="collection = item.value"
        >
          {{ item.label }}
        </button>
      </div>
      <div class="relative w-full sm:w-72">
        <Input v-model="keyword" type="search" placeholder="按标题或出处搜索已导入的文档" class="h-8 text-xs" />
      </div>
    </div>

    <div v-if="documentsQuery.isPending.value" class="space-y-2">
      <Skeleton v-for="index in 4" :key="index" class="h-14 w-full" />
    </div>

    <EmptyState
      v-else-if="!filtered.length"
      :icon="FolderOpen"
      :title="keyword.trim() ? '没有匹配的文档' : '这个类别还没有导入过文档'"
      description="点右上角「导入知识」，选一个文件，导入完成就会出现在这里，可以打开原文核对。"
    />

    <ul v-else class="divide-y divide-border rounded-md border border-border">
      <li v-for="doc in filtered" :key="doc.id" class="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
        <FileText :size="16" :stroke-width="1.75" class="shrink-0 text-muted-foreground" aria-hidden="true" />
        <div class="min-w-0 flex-1">
          <p class="truncate text-[13px] font-medium text-foreground" :title="doc.title">{{ doc.title }}</p>
          <p class="mt-0.5 truncate text-xs text-muted-foreground">
            {{ COLLECTION_LABEL[doc.collection] ?? doc.collection }}
            <template v-if="humanSource(doc.source)"> · 出处 {{ humanSource(doc.source) }}</template>
            · 切出 {{ doc.chunk_count }} 段
          </p>
        </div>
        <div class="flex shrink-0 items-center gap-1">
          <Button variant="ghost" size="xs" @click="openOriginal(doc)">
            <FolderOpen :size="13" :stroke-width="1.75" aria-hidden="true" />
            打开原文
          </Button>
          <Button variant="ghost" size="xs" class="text-muted-foreground hover:text-destructive" @click="removeMutation.mutate(doc.id)">
            <Trash2 :size="13" :stroke-width="1.75" aria-hidden="true" />
            删除
          </Button>
        </div>
      </li>
    </ul>

    <!-- 没有原件的条目：正文只读弹窗 -->
    <Dialog v-model:open="textOpen">
      <DialogContent class="sm:max-w-[680px]">
        <DialogHeader>
          <DialogTitle>{{ textDoc?.title }}</DialogTitle>
          <DialogDescription>
            {{ textDoc?.source ? `出处 ${textDoc.source} · ` : '' }}这条知识由分段组成，没有单独的原件文件；下面是全部正文。
          </DialogDescription>
        </DialogHeader>
        <div class="max-h-[60vh] overflow-y-auto rounded-md border border-border bg-muted/40 px-4 py-3">
          <pre class="text-[13px] leading-[1.8] break-words whitespace-pre-wrap text-foreground">{{ textDoc?.text }}</pre>
        </div>
      </DialogContent>
    </Dialog>
  </div>
</template>
