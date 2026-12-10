<script setup lang="ts">
/**
 * 编辑检索源：这是后端核验源注册表里的真配置，不是界面上的说明文字。
 * - 启停：关掉之后分析不再取这一源的数据；
 * - 取数方式：实时接口 / 离线快照 / 人工核验 / 关闭，对应后端 config/verifiers.yaml 的 mode；
 * - 更新间隔：多少天建议刷新一次，写进覆盖说明；
 * - 连通测试：按当前配置查一次、不落库，用来看凭据与字段映射通不通；
 * - 离线快照：官方不给接口的源，导入 JSON / CSV 快照后按快照取数。
 * 名称与能查到什么是注册表里的定义，这里只读——改了会和其他页面说法不一致。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CircleAlert, FileUp, LoaderCircle, PlugZap } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import SourceStatus from '@/components/retrieval/SourceStatus.vue'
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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { retrievalSourceApi } from '@/lib/data'
import { errorText } from '@/lib/api'
import type { RetrievalSource, RetrievalSourceInput, SourceMode } from '@/lib/types/agent'

const props = defineProps<{ source: RetrievalSource | null; saving: boolean; canConfigure: boolean }>()
const emit = defineEmits<{ submit: [input: RetrievalSourceInput] }>()
const open = defineModel<boolean>('open', { default: false })

const MODES: Array<{ value: SourceMode; label: string; hint: string }> = [
  { value: 'live', label: '实时接口', hint: '按接口实时查询；出网受联网策略约束。' },
  { value: 'snapshot', label: '离线快照', hint: '用已导入的快照取数，不实时出网。' },
  { value: 'manual', label: '人工查询', hint: '没有开放接口，由人查完把结果登记进来。' },
  { value: 'off', label: '关闭', hint: '该检索源不再取数。' },
]

const form = ref({ enabled: true, mode: 'live' as SourceMode, interval: 30, baseUrl: '' })
const testSubject = ref('')
const snapshotDate = ref('')
const snapshotFile = ref<File | null>(null)

watch(
  () => props.source,
  (source) => {
    if (!source) return
    form.value = {
      enabled: source.enabled ?? source.status !== 'disabled',
      mode: (source.mode ?? (source.status === 'manual' ? 'manual' : 'live')) as SourceMode,
      interval: source.refresh_interval_days ?? 30,
      baseUrl: source.base_url ?? '',
    }
    testSubject.value = ''
    snapshotDate.value = new Date().toISOString().slice(0, 10)
    snapshotFile.value = null
  },
)

/**
 * 开关与取数方式必须一致：打开开关时如果方式还是“关闭”，后端仍按停用处理，
 * 用户会以为开了却没生效。所以打开时自动补一个可用方式（人工源给 manual，其余给 live）。
 */
watch(
  () => form.value.enabled,
  (enabled) => {
    if (enabled && form.value.mode === 'off') {
      form.value.mode = props.source?.access === 'manual' || props.source?.status === 'manual' ? 'manual' : 'live'
    }
    if (!enabled) form.value.mode = 'off'
  },
)

const modeHint = computed(() => MODES.find((item) => item.value === form.value.mode)?.hint ?? '')

const snapshotsQuery = useQuery({
  queryKey: computed(() => ['retrieval', 'snapshots', props.source?.id ?? '']),
  queryFn: () => retrievalSourceApi.listSnapshots?.(props.source!.id) ?? Promise.resolve([]),
  enabled: computed(() => Boolean(props.source?.id) && open.value),
})

const snapshots = computed(() => snapshotsQuery.data.value ?? [])
const queryClient = useQueryClient()

const testMutation = useMutation({
  mutationFn: () =>
    retrievalSourceApi.dryRun?.(props.source!.id, testSubject.value.trim()) ?? Promise.reject(new Error('这一版连接失败测试')),
  onSuccess: (result) => {
    const facts = Object.entries(result.facts).slice(0, 3)
    const detail = facts.map(([key, value]) => `${key}：${String(value).slice(0, 40)}`).join('；')
    if (result.level === 'blocked') toast.warning(result.message)
    else toast.success(result.message, { description: detail || undefined })
  },
  onError: (error) => toast.error('检索失败', { description: errorText(error) }),
})

const snapshotMutation = useMutation({
  mutationFn: () => {
    if (!snapshotFile.value) throw new Error('还没有选文件')
    return retrievalSourceApi.importSnapshot!(props.source!.id, snapshotFile.value, snapshotDate.value)
  },
  onSuccess: (result) => {
    void queryClient.invalidateQueries({ queryKey: ['retrieval'] })
    toast.success(`快照已导入：${result.count} 条，数据日期 ${result.snapshot_date}`)
    snapshotFile.value = null
  },
  onError: (error) => toast.error('快照导入失败', { description: errorText(error) }),
})

function pickSnapshot(event: Event) {
  const input = event.target as HTMLInputElement
  snapshotFile.value = input.files?.[0] ?? null
}

function submit() {
  if (!props.source) return
  const status = form.value.enabled
    ? form.value.mode === 'manual'
      ? 'manual'
      : props.source.status === 'needs_credentials' && !props.source.has_credential
        ? 'needs_credentials'
        : 'available'
    : 'disabled'
  emit('submit', {
    id: props.source.id,
    name: props.source.name,
    group: props.source.group,
    provides: props.source.provides,
    status,
    detail: props.source.detail,
    coverage: props.source.coverage,
    enabled: form.value.enabled,
    mode: form.value.mode,
    refresh_interval_days: form.value.interval,
    base_url: form.value.baseUrl.trim() || null,
  })
}
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-[600px]">
      <DialogHeader>
        <DialogTitle>配置检索源 · {{ source?.name }}</DialogTitle>
        <DialogDescription>这里的改动写进后端的检索源配置，分析时就按这个配置取数；每次改动都记进审计。</DialogDescription>
      </DialogHeader>

      <div v-if="source" class="grid gap-4">
        <!-- 只读：注册表里的定义 -->
        <div class="rounded-md border border-border bg-muted/40 px-3.5 py-3">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <p class="text-[13px] font-medium text-foreground">{{ source.name }}</p>
              <p class="mt-1 text-xs leading-[1.6] text-foreground-3">能取到：{{ source.provides }}</p>
            </div>
            <SourceStatus :status="source.status" />
          </div>
        </div>

        <!-- 启停 -->
        <label class="flex items-start justify-between gap-3 rounded-md border border-border px-3.5 py-3">
          <span class="min-w-0">
            <span class="block text-[13px] font-medium text-foreground">在分析中使用此检索源</span>
            <span class="mt-0.5 block text-xs leading-[1.6] text-muted-foreground">
              关闭后分析不读取该源数据，报告中对应事实记为未分析，不会视为“已查未见异常”。
            </span>
          </span>
          <Switch v-model="form.enabled" class="mt-0.5 shrink-0" :disabled="!canConfigure" aria-label="在分析中使用此检索源" />
        </label>

        <!-- 取数方式 -->
        <div class="grid gap-1.5">
          <Label class="text-[13px]">取数方式</Label>
          <Select v-model="form.mode" :disabled="!canConfigure || !form.enabled">
            <SelectTrigger class="h-10 w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="mode in MODES" :key="mode.value" :value="mode.value">{{ mode.label }}</SelectItem>
            </SelectContent>
          </Select>
          <p class="text-xs leading-[1.6] text-muted-foreground">{{ modeHint }}</p>
        </div>

        <!-- 接口地址 -->
        <div class="grid gap-1.5">
          <Label for="src-base-url" class="text-[13px]">
            接口地址
            <span class="font-normal text-muted-foreground">（留空用官方地址）</span>
          </Label>
          <Input
            id="src-base-url"
            v-model="form.baseUrl"
            class="h-10"
            :placeholder="source.official_url || 'https://api.example.com/v1'"
            :disabled="!canConfigure || form.mode !== 'live'"
          />
          <p class="text-xs leading-[1.6] text-muted-foreground">
            走代理或网关时填这里；留空则用注册表里的官方地址。要和联网白名单里的域名一致。
          </p>
        </div>

        <!-- 更新间隔 -->
        <div class="grid gap-1.5">
          <Label for="src-interval" class="text-[13px]">建议更新间隔（天）</Label>
          <Input id="src-interval" v-model.number="form.interval" type="number" min="1" max="3650" class="h-10 max-w-[160px]" :disabled="!canConfigure" />
          <p class="text-xs leading-[1.6] text-muted-foreground">超过这个天数没有更新，覆盖说明里会提示数据可能过期。</p>
        </div>

        <!-- 连通测试 -->
        <div v-if="canConfigure" class="rounded-md border border-border px-3.5 py-3">
          <p class="text-[13px] font-medium text-foreground">连通测试</p>
          <p class="mt-0.5 text-xs leading-[1.6] text-muted-foreground">
            按当前配置查一次，不保存结果。用来看凭据、出网白名单与字段映射通不通。
          </p>
          <div class="mt-2.5 flex gap-2">
            <Input v-model="testSubject" class="h-9 flex-1" placeholder="填一个企业全名" />
            <Button variant="outline" size="sm" :disabled="!testSubject.trim() || testMutation.isPending.value" @click="testMutation.mutate()">
              <LoaderCircle v-if="testMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
              <PlugZap v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
              查一次
            </Button>
          </div>
        </div>

        <!-- 快照 -->
        <div v-if="form.mode === 'snapshot'" class="rounded-md border border-dashed border-border px-3.5 py-3">
          <p class="text-[13px] font-medium text-foreground">离线快照</p>
          <p class="mt-0.5 text-xs leading-[1.6] text-muted-foreground">
            官方不给接口时，从官方系统导出数据存成 JSON 或 CSV 再导入。导入后这一源按快照取数，数据日期写进结论。
          </p>
          <ul v-if="snapshots.length" class="mt-2 space-y-1">
            <li v-for="snapshot in snapshots.slice(0, 4)" :key="snapshot.id" class="flex items-baseline justify-between gap-2 text-xs">
              <span class="num text-foreground">{{ snapshot.snapshot_date }}</span>
              <span class="text-muted-foreground">{{ snapshot.count }} 条</span>
            </li>
          </ul>
          <div class="mt-2.5 grid gap-2 sm:grid-cols-[1fr_150px]">
            <label
              class="flex cursor-pointer items-center justify-center gap-2 rounded-sm border border-dashed border-line-strong px-3 py-2 text-xs text-muted-foreground transition-colors hover:border-primary hover:text-foreground"
            >
              <FileUp :size="14" :stroke-width="1.75" aria-hidden="true" />
              {{ snapshotFile ? snapshotFile.name : '选择文件（.json / .csv）' }}
              <input type="file" accept=".json,.csv" class="sr-only" @change="pickSnapshot" />
            </label>
            <Input v-model="snapshotDate" type="date" class="h-9" aria-label="快照数据日期" />
          </div>
          <Button
            class="mt-2"
            variant="outline"
            size="sm"
            :disabled="!snapshotFile || !snapshotDate || snapshotMutation.isPending.value"
            @click="snapshotMutation.mutate()"
          >
            <LoaderCircle v-if="snapshotMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            导入快照
          </Button>
        </div>

        <p v-if="!canConfigure" class="flex items-start gap-1.5 text-xs leading-[1.6] text-muted-foreground">
          <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          没有配置检索源的权限，这一页只能看。
        </p>
      </div>

      <DialogFooter>
        <Button variant="outline" @click="open = false">取消</Button>
        <Button :disabled="!canConfigure || saving" @click="submit">{{ saving ? '正在保存…' : '保存配置' }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
