<script setup lang="ts">
/**
 * 真实项目的上传区：选材料类型与投标人后上传单份文件，或者整文件夹拖入按投标人建档。
 * 上传队列完成时会刷新项目的材料数据（夹具项目不用这个组件，不能真的上传）。
 */
import { useQueryClient } from '@tanstack/vue-query'
import type { QueryCacheNotifyEvent } from '@tanstack/query-core'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import FolderDropZone from '@/components/wizard/FolderDropZone.vue'
import UploadZone from '@/components/project/UploadZone.vue'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { ROLES } from '@/lib/format'
import type { DocumentRole } from '@/lib/types'
import type { MaterialBidder } from '@/lib/types/analysis'

const props = defineProps<{ projectId: string; bidders: MaterialBidder[] }>()

const queryClient = useQueryClient()
const role = ref<DocumentRole>('bid')
const bidderId = ref<string>('')
const bidderValue = computed({
  get: () => (role.value === 'bid' ? bidderId.value : '__none__'),
  set: (value: string) => {
    bidderId.value = value === '__none__' ? '' : value
  },
})

const roleOptions = (Object.keys(ROLES) as DocumentRole[]).map((key) => ({ value: key, label: ROLES[key]!.label }))

// 换了材料类型或投标人，空着开始传
watch([role, () => props.bidders], () => {
  if (role.value !== 'bid') return
  if (bidderId.value && !props.bidders.some((bidder) => bidder.id === bidderId.value)) bidderId.value = ''
})

// 上传队列每完成一条都会刷新 ['project', id]（useUploadQueue 里做的）：
// 这里顺着订阅缓存更新，把材料列表也刷一遍，文件与状态就跟着变。
function onCacheUpdate(event: QueryCacheNotifyEvent) {
  if (!('query' in event) || event.type !== 'updated') return
  const key = event.query.queryKey
  if (Array.isArray(key) && key[0] === 'project' && key[1] === props.projectId) {
    void queryClient.invalidateQueries({ queryKey: ['materials', props.projectId] })
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
  }
}
let unsubscribe: (() => void) | null = null
onMounted(() => {
  unsubscribe = queryClient.getQueryCache().subscribe(onCacheUpdate)
})
onBeforeUnmount(() => unsubscribe?.())
</script>

<template>
  <div class="space-y-4">
    <div class="grid gap-4 sm:grid-cols-2">
      <div class="space-y-2">
        <Label for="upload-role">材料类型</Label>
        <Select v-model="role">
          <SelectTrigger id="upload-role" class="w-full">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="option in roleOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div class="space-y-2">
        <Label for="upload-bidder">所属投标人<span v-if="role === 'bid'" class="text-destructive"> *</span></Label>
        <Select v-model="bidderValue" :disabled="role !== 'bid'">
          <SelectTrigger id="upload-bidder" class="w-full">
            <SelectValue placeholder="选哪家投标人的文件" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__none__">不指定</SelectItem>
            <SelectItem v-for="bidder in bidders" :key="bidder.id" :value="bidder.id">
              {{ bidder.name }}
            </SelectItem>
          </SelectContent>
        </Select>
        <p v-if="role === 'bid' && !bidders.length" class="text-xs leading-[1.6] text-muted-foreground">
          项目里还没有投标人。用下面的整文件夹拖入，会按文件夹名自动建档。
        </p>
      </div>
    </div>

    <UploadZone
      :key="`${role}-${bidderId}`"
      :project-id="projectId"
      :role="role"
      :bidder-id="role === 'bid' ? bidderId || null : null"
      :label="`上传${ROLES[role].label}：点选或拖入文件`"
    />

    <!-- 只在选“投标文件”时出现：拖进来的文件一律挂在某一家投标人名下，
         选招标资料或平台导出表时摆一块“各家投标文件”的上传区只会让人误操作 -->
    <div v-if="role === 'bid'" class="border-t border-border pt-4">
      <p class="mb-2 text-[13px] font-medium text-foreground">各家投标文件批量上传</p>
      <FolderDropZone :project-id="projectId" />
    </div>
  </div>
</template>
