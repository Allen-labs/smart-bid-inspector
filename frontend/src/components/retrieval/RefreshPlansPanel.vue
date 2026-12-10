<script setup lang="ts">
/**
 * 刷新计划：哪些检索源按多少天自动取一次数（GET/POST/PUT /api/refresh-plans），
 * 以及每次执行的结果（/api/refresh-plans/{id}/run 与 /api/refresh-runs）。
 * 后端这组接口要求「配置检索源」权限，没有权限的人整块看不到。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CalendarClock, CircleCheck, CircleX, LoaderCircle, Play, Plus } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { errorText } from '@/lib/api'
import { refreshApi } from '@/lib/api/external'
import { formatTime } from '@/lib/format'
import type { RetrievalSource } from '@/lib/types/agent'

const props = defineProps<{
  /** 全部检索源：取名字、给新建计划选候选 */
  sources: RetrievalSource[]
}>()

const queryClient = useQueryClient()

const plansQuery = useQuery({ queryKey: ['retrieval', 'plans'], queryFn: () => refreshApi.plans() })
const runsQuery = useQuery({ queryKey: ['retrieval', 'runs'], queryFn: () => refreshApi.runs({}) })

const plans = computed(() => plansQuery.data.value ?? [])
const runs = computed(() => (runsQuery.data.value?.items ?? []).slice(0, 6))

function invalidate() {
  void queryClient.invalidateQueries({ queryKey: ['retrieval', 'plans'] })
  void queryClient.invalidateQueries({ queryKey: ['retrieval', 'runs'] })
  void queryClient.invalidateQueries({ queryKey: ['retrieval', 'platform'] })
}

const sourceName = (verifierId: string): string =>
  props.sources.find((source) => source.id === verifierId)?.name ?? verifierId

/* ---------------------------------- 启停与立即执行 ---------------------------------- */

const toggleMutation = useMutation({
  mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => refreshApi.update(id, { enabled }),
  onSuccess: (plan) => {
    invalidate()
    toast.success(plan.enabled ? `已启用「${sourceName(plan.verifier_id)}」的刷新计划` : `已停用「${sourceName(plan.verifier_id)}」的刷新计划`)
  },
  onError: (error) => toast.error('没有保存成功', { description: errorText(error) }),
})

const runMutation = useMutation({
  mutationFn: (id: string) => refreshApi.runNow(id),
  onSuccess: (run) => {
    invalidate()
    if (run.status === 'failed') toast.error(`「${sourceNameOfPlan(run.plan_id)}」执行失败`, { description: run.error || undefined })
    else toast.success(`「${sourceNameOfPlan(run.plan_id)}」执行完成，记录已更新`)
  },
  onError: (error) => toast.error('没有执行成功', { description: errorText(error) }),
})

const planName = computed(() => new Map(plans.value.map((plan) => [plan.id, plan.verifier_id])))
function sourceNameOfPlan(planId: string): string {
  const verifierId = planName.value.get(planId) ?? planId
  return sourceName(verifierId)
}

/* ---------------------------------- 新建计划 ---------------------------------- */

const newVerifierId = ref('')
const newInterval = ref(30)

/** 已经有计划的检索源不再重复建 */
const candidates = computed(() => props.sources.filter((source) => !plans.value.some((plan) => plan.verifier_id === source.id)))

const createMutation = useMutation({
  mutationFn: () => {
    if (!newVerifierId.value) throw new Error('先选一个检索源')
    return refreshApi.create({ verifier_id: newVerifierId.value, interval_days: newInterval.value, enabled: true })
  },
  onSuccess: (plan) => {
    invalidate()
    newVerifierId.value = ''
    newInterval.value = 30
    toast.success(`已为「${sourceName(plan.verifier_id)}」建立刷新计划，每 ${plan.interval_days} 天自动取一次数`)
  },
  onError: (error) => toast.error('没有建成刷新计划', { description: errorText(error) }),
})
</script>

<template>
  <Panel title="刷新计划" description="配了凭据或快照的检索源按计划自动取数，执行记录在下面" flush>
    <template #actions>
      <span class="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <CalendarClock class="size-3.5" :stroke-width="1.75" />
        执行时要过联网网关，离线状态不会出网
      </span>
    </template>

    <!-- 加载骨架 -->
    <div v-if="plansQuery.isPending.value" class="space-y-2 px-5 py-4">
      <Skeleton v-for="n in 3" :key="n" class="h-10 w-full" />
    </div>

    <ErrorNotice v-else-if="plansQuery.isError.value" :error="plansQuery.error.value" @retry="plansQuery.refetch()" />

    <template v-else>
      <!-- 空态 -->
      <div v-if="!plans.length" class="px-5 py-2">
        <EmptyState
          :icon="CalendarClock"
          title="还没有刷新计划"
          description="给一个已接入的检索源建一个计划，到日子自动取数；也可以随时点「立即执行」。"
        />
      </div>

      <Table v-else class="table-fixed">
        <TableHeader>
          <TableRow class="bg-muted/50 hover:bg-muted/50">
            <TableHead scope="col" class="w-[24%] pl-5">检索源</TableHead>
            <TableHead scope="col" class="w-[110px]">间隔（天）</TableHead>
            <TableHead scope="col" class="w-[150px]">上次运行</TableHead>
            <TableHead scope="col" class="w-[150px]">下次运行</TableHead>
            <TableHead scope="col" class="w-[84px]">启用</TableHead>
            <TableHead scope="col" class="pr-5 text-right">操作</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow v-for="plan in plans" :key="plan.id" class="h-12 transition-colors duration-150 hover:bg-muted/60">
            <TableCell class="pl-5 text-[13px] font-medium text-foreground">
              <span class="block truncate" :title="sourceName(plan.verifier_id)">{{ sourceName(plan.verifier_id) }}</span>
            </TableCell>
            <TableCell class="num text-[13px] text-foreground">{{ plan.interval_days }}</TableCell>
            <TableCell class="text-[13px] text-muted-foreground tabular-nums">
              {{ plan.last_run_at ? formatTime(plan.last_run_at) : '还没有运行' }}
            </TableCell>
            <TableCell class="text-[13px] text-muted-foreground tabular-nums">
              {{ plan.next_run_at ? formatTime(plan.next_run_at) : '—' }}
            </TableCell>
            <TableCell>
              <Switch
                :model-value="plan.enabled"
                :disabled="toggleMutation.isPending.value"
                :aria-label="`启停「${sourceName(plan.verifier_id)}」的刷新计划`"
                @update:model-value="(value: boolean) => toggleMutation.mutate({ id: plan.id, enabled: value })"
              />
            </TableCell>
            <TableCell class="pr-5 text-right">
              <Button
                variant="outline"
                size="xs"
                :disabled="runMutation.isPending.value"
                @click="runMutation.mutate(plan.id)"
              >
                <LoaderCircle v-if="runMutation.isPending.value" class="size-3 animate-spin" :stroke-width="1.75" aria-hidden="true" />
                <Play v-else class="size-3" :stroke-width="1.75" aria-hidden="true" />
                立即执行
              </Button>
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>

      <!-- 最近执行记录 -->
      <div v-if="runs.length" class="border-t border-border px-5 py-3.5">
        <p class="text-xs font-semibold text-muted-foreground">最近执行</p>
        <ul class="mt-2 space-y-1.5">
          <li v-for="run in runs" :key="run.id" class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
            <span class="num w-[128px] shrink-0">{{ formatTime(run.started_at) }}</span>
            <span class="max-w-[220px] truncate text-foreground">{{ sourceNameOfPlan(run.plan_id) }}</span>
            <span
              class="inline-flex items-center gap-1 font-medium"
              :class="run.status === 'succeeded' ? 'text-grade-ok' : run.status === 'failed' ? 'text-grade-high' : 'text-grade-suspect'"
            >
              <CircleCheck v-if="run.status === 'succeeded'" class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
              <CircleX v-else-if="run.status === 'failed'" class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
              <LoaderCircle v-else class="size-3.5 animate-spin" :stroke-width="1.75" aria-hidden="true" />
              {{ run.status === 'succeeded' ? '成功' : run.status === 'failed' ? '失败' : '进行中' }}
            </span>
            <span v-if="run.error" class="min-w-0 truncate" :title="run.error">{{ run.error }}</span>
          </li>
        </ul>
      </div>

      <!-- 新建计划 -->
      <div v-if="candidates.length" class="flex flex-wrap items-end gap-3 border-t border-border px-5 py-4">
        <div class="grid gap-1.5">
          <Label for="plan-verifier" class="text-xs text-muted-foreground">检索源</Label>
          <Select v-model="newVerifierId">
            <SelectTrigger id="plan-verifier" class="h-9 w-64 text-[13px]">
              <SelectValue placeholder="选择检索源" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem v-for="source in candidates" :key="source.id" :value="source.id">{{ source.name }}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div class="grid gap-1.5">
          <Label for="plan-interval" class="text-xs text-muted-foreground">间隔（天）</Label>
          <Input id="plan-interval" v-model.number="newInterval" type="number" min="1" max="3650" class="num h-9 w-28" />
        </div>
        <Button
          variant="outline"
          size="sm"
          class="h-9"
          :disabled="!newVerifierId || createMutation.isPending.value"
          @click="createMutation.mutate()"
        >
          <Plus class="size-3.5" :stroke-width="1.75" aria-hidden="true" />
          建立计划
        </Button>
      </div>
    </template>
  </Panel>
</template>
