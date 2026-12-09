<script setup lang="ts">
/**
 * 导入规则包：上传一份 YAML（或含 YAML 的 zip），由后端校验后写成一个领域包。
 *
 * 校验是真的：结构不对的行整条跳过并在这里逐条列出原因，合规的行正常入库。
 * 导入只落盘，不改运行中的进程——下一次分析读领域包时生效，所以导入成功后会写清这一点。
 */
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { CheckCircle2, CircleAlert, FileArchive, LoaderCircle, Upload } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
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
import { errorText } from '@/lib/api'
import { formRequest } from '@/lib/api/http'

interface ImportResult {
  pack_id: string
  name: string
  stage: string
  rule_count: number
  version: string | null
  skipped: Array<{ reason: string }>
  written: string[]
}

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ 'update:open': [value: boolean]; imported: [] }>()

const queryClient = useQueryClient()

const file = ref<File | null>(null)
const packName = ref('')
const result = ref<ImportResult | null>(null)

const MAX_BYTES = 20 * 1024 * 1024

const check = computed(() => {
  if (!file.value) return null
  if (!/\.(yaml|yml|zip)$/i.test(file.value.name)) return { ok: false, text: '只能是 .yaml / .yml / .zip' }
  if (file.value.size > MAX_BYTES) return { ok: false, text: `文件 ${(file.value.size / 1024 / 1024).toFixed(1)} MB，超过 20 MB 上限` }
  return { ok: true, text: `${(file.value.size / 1024).toFixed(0)} KB，上传后由后端逐条校验结构` }
})

const importMutation = useMutation({
  mutationFn: () => {
    if (!file.value) throw new Error('还没有选文件')
    const form = new FormData()
    form.append('file', file.value, file.value.name)
    if (packName.value.trim()) form.append('name', packName.value.trim())
    return formRequest<ImportResult>('/knowledge/rules/import', 'POST', form)
  },
  onSuccess: (data) => {
    result.value = data
    void queryClient.invalidateQueries({ queryKey: ['rules'] })
    emit('imported')
    if (data.skipped.length) {
      toast.warning(`导入 ${data.rule_count} 条，跳过 ${data.skipped.length} 条`, { description: '跳过原因列在下面，改好后可以再导一次' })
    } else {
      toast.success(`规则包「${data.name}」已导入，共 ${data.rule_count} 条`)
    }
  },
  onError: (error) => toast.error('没有导入成功', { description: errorText(error) }),
})

function pick(event: Event) {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] ?? null
  result.value = null
}

function close() {
  emit('update:open', false)
}

watch(
  () => props.open,
  (value) => {
    if (value) return
    file.value = null
    packName.value = ''
    result.value = null
  },
)
</script>

<template>
  <Dialog :open="open" @update:open="emit('update:open', $event)">
    <DialogContent class="sm:max-w-[620px]">
      <DialogHeader>
        <DialogTitle>导入规则包</DialogTitle>
        <DialogDescription>
          规则包是一份 YAML，含 pack 信息与 rules 列表。上传后逐条校验：合规的入库成一个领域包，不合规的整条跳过并列出原因。
        </DialogDescription>
      </DialogHeader>

      <!-- 已经导入成功：显示结果 -->
      <div v-if="result" class="grid gap-3">
        <div class="flex items-start gap-2.5 rounded-md border border-grade-ok-border bg-grade-ok-bg px-3.5 py-3">
          <CheckCircle2 :size="16" :stroke-width="1.9" class="mt-0.5 shrink-0 text-grade-ok" aria-hidden="true" />
          <div class="min-w-0">
            <p class="text-[13px] font-medium text-foreground">「{{ result.name }}」已写入，共 {{ result.rule_count }} 条{{ result.version ? ` · 版本 ${result.version}` : '' }}</p>
            <p class="mt-0.5 text-xs leading-[1.6] text-foreground-3">
              落在 {{ result.written.join('、') }}；下一次分析读领域包时生效，已出过的结论不变。
            </p>
          </div>
        </div>

        <div v-if="result.skipped.length" class="rounded-md border border-grade-high-border bg-grade-high-bg px-3.5 py-3">
          <p class="flex items-center gap-1.5 text-[13px] font-medium text-grade-high">
            <CircleAlert :size="14" :stroke-width="1.75" aria-hidden="true" />
            跳过了 {{ result.skipped.length }} 条
          </p>
          <ul class="mt-1.5 space-y-1">
            <li v-for="(item, index) in result.skipped.slice(0, 8)" :key="index" class="text-xs leading-[1.6] text-foreground">
              · {{ item.reason }}
            </li>
          </ul>
          <p v-if="result.skipped.length > 8" class="mt-1 text-xs text-muted-foreground">还有 {{ result.skipped.length - 8 }} 条，改好后再导一次。</p>
        </div>
      </div>

      <!-- 选文件 -->
      <template v-else>
        <label
          class="mt-1 flex cursor-pointer flex-col items-center justify-center rounded-md border border-dashed border-line-strong px-6 py-9 text-center transition-colors hover:border-primary hover:bg-primary-soft/30"
        >
          <FileArchive :size="22" :stroke-width="1.6" class="text-muted-foreground" aria-hidden="true" />
          <span class="mt-3 text-[13px] font-medium text-foreground">{{ file ? file.name : '选择规则包，或把文件拖到这里' }}</span>
          <span class="mt-1 text-[12px] text-muted-foreground">.yaml / .yml，或含 YAML 的 .zip，不超过 20 MB</span>
          <input type="file" accept=".yaml,.yml,.zip" class="sr-only" @change="pick" />
        </label>

        <p v-if="check" class="mt-2 flex items-start gap-1.5 text-xs leading-[1.6]" :class="check.ok ? 'text-muted-foreground' : 'text-grade-high'">
          <component :is="check.ok ? CheckCircle2 : CircleAlert" :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          {{ check.text }}
        </p>

        <div class="mt-2 grid gap-1.5">
          <Label for="pack-name" class="text-[13px]">包名（可以不填，默认用包内声明的名字）</Label>
          <Input id="pack-name" v-model="packName" class="h-10" placeholder="如：本单位 2027 年补充规则" />
        </div>

        <p class="mt-3 flex items-start gap-1.5 rounded-md border border-border bg-muted/50 px-3.5 py-2.5 text-[12px] leading-[1.65] text-muted-foreground">
          <CircleAlert :size="14" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          校验项：规则编号、所属特征（B1–B10 或 A1–A7）、名称、等级、判定信号的结构；编号重复只保留第一条。导入与改动都记进审计。
        </p>
      </template>

      <DialogFooter>
        <template v-if="result">
          <Button @click="close">关闭</Button>
        </template>
        <template v-else>
          <Button variant="outline" :disabled="importMutation.isPending.value" @click="close">取消</Button>
          <Button :disabled="!file || !check?.ok || importMutation.isPending.value" @click="importMutation.mutate()">
            <LoaderCircle v-if="importMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            <Upload v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
            {{ importMutation.isPending.value ? '正在校验…' : '校验并导入' }}
          </Button>
        </template>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
