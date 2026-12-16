<script setup lang="ts">
/**
 * 项目设置：项目信息、分析开关、归档与删除。
 *
 * 三块都真写库：
 * - 项目信息（名称、采购方式、适用范围、复核人、阶段）走 PATCH /projects/{id}；
 * - 归档把项目转为只读，可以让列表清爽，也能随时取消；
 * - 删除不可逆，二次确认里写明会删掉什么、保留什么。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Archive, ArchiveRestore, BookOpen, CircleAlert, Cpu, Globe, ListChecks, Trash2, Users } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { toast } from 'vue-sonner'

import Panel from '@/components/common/Panel.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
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
import { useAuth } from '@/composables/useAuth'
import { useProject } from '@/composables/useData'
import { errorText } from '@/lib/api'
import { networkApi } from '@/lib/api/external'
import { rulesApi } from '@/lib/api/rules'
import { projectsApi } from '@/lib/api/project'
import { formatTime, PROCUREMENT_MODES } from '@/lib/format'
import { INDUSTRIES, PROJECT_STATUS } from '@/lib/grades'
import type { Jurisdiction, ProjectUpdate } from '@/lib/types/project'

const props = defineProps<{ projectId: string }>()
const emit = defineEmits<{ deleted: [] }>()
const queryClient = useQueryClient()
const router = useRouter()
const auth = useAuth()
const project = useProject(() => props.projectId)
const detail = computed(() => project.data.value)
// 展示模型只保留卡片/报告需要的字段；设置必须读原始 Project，才能拿到完整开关与 group_name。
const settingsQuery = useQuery({
  queryKey: computed(() => ['project', props.projectId, 'settings']),
  queryFn: () => projectsApi.get(props.projectId),
  enabled: computed(() => Boolean(props.projectId)),
  retry: false,
})
const settingsProject = computed(() => settingsQuery.data.value)

const templatesQuery = useQuery({
  queryKey: ['rules', 'templates'],
  queryFn: () => rulesApi.templates(),
  enabled: computed(() => Boolean(props.projectId)),
  retry: false,
})
const templates = computed(() => templatesQuery.data.value ?? [])

const canConfigure = computed(() => auth.has('project.configure'))
const archived = computed(() => Boolean(detail.value?.archived_at))

const policyQuery = useQuery({
  queryKey: computed(() => ['project', props.projectId, 'network-policy']),
  queryFn: () => networkApi.getProject(props.projectId),
  enabled: computed(() => Boolean(props.projectId)),
  retry: false,
})
const network = computed(() => policyQuery.data.value)

function refresh() {
  for (const key of ['project', 'projects', 'materials', 'analysis', 'runs']) {
    void queryClient.invalidateQueries({ queryKey: [key] })
  }
}

/* ---------------------------------- 项目信息 ---------------------------------- */

const form = ref({
  name: '',
  procurement_mode: '',
  jurisdiction: 'gov' as Jurisdiction,
  industry: '',
  group_name: '',
  rule_template_id: 'builtin-standard',
})

watch(
  settingsProject,
  (value) => {
    if (!value) return
    form.value = {
      name: value.name,
      procurement_mode: value.procurement_mode || '',
      jurisdiction: value.jurisdiction ?? 'gov',
      industry: value.industry ?? '',
      group_name: value.group_name ?? '',
      rule_template_id: value.rule_template_id || 'builtin-standard',
    }
  },
  { immediate: true },
)

const JURISDICTIONS: ReadonlyArray<{ value: Jurisdiction; label: string }> = [
  { value: 'gov', label: '政府采购' },
  { value: 'construction', label: '建设工程' },
  { value: 'common', label: '通用' },
]

const saveInfo = useMutation({
  mutationFn: () =>
    projectsApi.update(props.projectId, {
      name: form.value.name.trim(),
      procurement_mode: form.value.procurement_mode.trim() || null,
      jurisdiction: form.value.jurisdiction,
      industry: form.value.industry || null,
      group_name: form.value.group_name.trim() || null,
      rule_template_id: form.value.rule_template_id || null,
    }),
  onSuccess: () => {
    refresh()
    toast.success('项目信息已保存')
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

/* ---------------------------------- 分析开关 ---------------------------------- */

type AnalysisSwitchPatch = Pick<
  ProjectUpdate,
  'rule_analysis_enabled' | 'model_judgement_enabled' | 'knowledge_recall_enabled'
>

const analysisMutation = useMutation({
  mutationFn: (patch: AnalysisSwitchPatch) => projectsApi.update(props.projectId, patch),
  onSuccess: () => {
    refresh()
    toast.success('已保存；下一次分析按这个设置执行')
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

const networkMutation = useMutation({
  mutationFn: (mode: 'offline' | 'restricted') => networkApi.updateProject(props.projectId, { mode }),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['project', props.projectId, 'network-policy'] })
    toast.success('已保存；项目的联网策略不能比全局更宽')
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})
const isRestricted = computed(() => network.value?.mode !== 'offline')

/* ---------------------------------- 归档与删除 ---------------------------------- */

const archiveMutation = useMutation({
  mutationFn: (next: boolean) => projectsApi.update(props.projectId, { archived: next }),
  onSuccess: (_data, next) => {
    refresh()
    toast.success(next ? '项目已归档，现在只读' : '已取消归档，可以继续处理')
  },
  onError: (error) => toast.error('操作失败', { description: errorText(error) }),
})

const deleteOpen = ref(false)
const confirmName = ref('')
const removeMutation = useMutation({
  mutationFn: () => projectsApi.remove(props.projectId),
  onSuccess: () => {
    deleteOpen.value = false
    // 先把这个项目的缓存全部清掉，再跳转：否则页面还会拿已删的编号去请求，留下一条无意义的 404
    for (const key of ['project', 'materials', 'analysis', 'runs', 'progress', 'report', 'tender-check']) {
      queryClient.removeQueries({ queryKey: [key, props.projectId] })
    }
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
    void queryClient.invalidateQueries({ queryKey: ['overview'] })
    toast.success('项目已删除')
    emit('deleted')
    void router.replace('/projects')
  },
  onError: (error) => toast.error('删除失败', { description: errorText(error) }),
})
const canDelete = computed(() => confirmName.value.trim() === (detail.value?.name ?? '').trim())
</script>

<template>
  <div v-if="detail && settingsProject" class="flex flex-col gap-4">
    <!-- 归档提示条 -->
    <div
      v-if="archived"
      class="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-grade-pending-border bg-grade-pending-bg px-4 py-3"
    >
      <p class="flex min-w-0 items-center gap-2 text-[13px] text-grade-pending">
        <Archive :size="15" :stroke-width="1.75" class="shrink-0" aria-hidden="true" />
        这个项目已归档，材料、设置与重新分析都只读。取消归档后可继续处理。
      </p>
      <Button
        v-if="canConfigure"
        variant="outline"
        size="sm"
        class="ml-auto"
        :disabled="archiveMutation.isPending.value"
        @click="archiveMutation.mutate(false)"
      >
        <ArchiveRestore :size="14" :stroke-width="1.75" aria-hidden="true" />
        取消归档
      </Button>
    </div>

    <div class="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <!-- 项目信息：可改 -->
      <div class="flex flex-col gap-4">
        <Panel title="项目信息" description="保存后立刻生效；已出的分析结论不受影响">
          <div class="grid gap-3.5">
            <div class="grid gap-1.5">
              <Label for="project-name" class="text-[13px]">项目名称</Label>
              <Input id="project-name" v-model="form.name" class="h-10" :disabled="!canConfigure || archived" placeholder="如：2026 年市政道路照明设施养护采购" />
            </div>
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="grid gap-1.5">
                <Label class="text-[13px]">采购方式</Label>
                <Select v-model="form.procurement_mode" :disabled="!canConfigure || archived">
                  <SelectTrigger class="h-10 w-full"><SelectValue placeholder="选择采购方式" /></SelectTrigger>
                  <SelectContent>
                    <SelectItem v-for="mode in PROCUREMENT_MODES" :key="mode" :value="mode">{{ mode }}</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div class="grid gap-1.5">
                <Label class="text-[13px]">适用范围</Label>
                <Select v-model="form.jurisdiction" :disabled="!canConfigure || archived">
                  <SelectTrigger class="h-10 w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem v-for="item in JURISDICTIONS" :key="item.value" :value="item.value">{{ item.label }}</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="grid gap-1.5">
                <Label class="text-[13px]">所属行业</Label>
                <Select v-model="form.industry" :disabled="!canConfigure || archived">
                  <SelectTrigger class="h-10 w-full"><SelectValue placeholder="按通用处理" /></SelectTrigger>
                  <SelectContent>
                    <SelectItem v-for="item in INDUSTRIES" :key="item.key" :value="item.key">{{ item.name }}</SelectItem>
                  </SelectContent>
                </Select>
                <p class="text-xs leading-5 text-muted-foreground">决定知识库按哪个领域检索依据。</p>
              </div>
              <div class="grid gap-1.5">
                <Label for="project-group" class="text-[13px]">归口分组</Label>
                <Input id="project-group" v-model="form.group_name" class="h-10" :disabled="!canConfigure || archived" placeholder="如：集团采购评审" />
                <p class="text-xs leading-5 text-muted-foreground">列表与页头显示用，可留空。</p>
              </div>
            </div>
            <div class="flex flex-wrap items-center justify-between gap-3">
              <p class="text-xs text-muted-foreground">
                经办人：{{ detail.owner }} · 创建于
                <span class="num">{{ formatTime(detail.created_at, false) }}</span>
              </p>
              <Button size="sm" :disabled="!canConfigure || archived || !form.name.trim() || saveInfo.isPending.value" @click="saveInfo.mutate()">
                {{ saveInfo.isPending.value ? '正在保存…' : '保存项目信息' }}
              </Button>
            </div>
          </div>
        </Panel>

        <!-- 分析开关 -->
        <Panel title="分析设置" description="保存后自下一次分析起生效，已出的结论不变">
          <div class="grid gap-3 sm:grid-cols-2">
            <label class="flex items-start justify-between gap-3 rounded-md border border-border px-3.5 py-3">
              <span class="flex min-w-0 gap-3">
                <ListChecks :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
                <span class="min-w-0">
                  <span class="block text-[13px] font-medium text-foreground">自动规则分析</span>
                  <span class="mt-0.5 block text-xs leading-[1.55] text-muted-foreground">
                    54 条自动分析，1 条（B7-01）仅人工核验；关闭规则前请先关闭模型复核。
                  </span>
                </span>
              </span>
              <Switch
                :model-value="settingsProject.rule_analysis_enabled !== false"
                class="mt-0.5 shrink-0"
                :disabled="!canConfigure || archived || analysisMutation.isPending.value"
                aria-label="自动规则分析"
                @update:model-value="(value) => analysisMutation.mutate({ rule_analysis_enabled: Boolean(value) })"
              />
            </label>

            <label class="flex items-start justify-between gap-3 rounded-md border border-border px-3.5 py-3">
              <span class="flex min-w-0 gap-3">
                <Cpu :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
                <span class="min-w-0">
                  <span class="block text-[13px] font-medium text-foreground">调用模型复核线索</span>
                  <span class="mt-0.5 block text-xs leading-[1.55] text-muted-foreground">
                    开启后，标前/标中规则线索与项目归纳可调用模型；关闭后逐条复核和项目归纳均不调用模型，仅保留规则结果。
                  </span>
                </span>
              </span>
              <Switch
                :model-value="settingsProject.model_judgement_enabled !== false"
                class="mt-0.5 shrink-0"
                :disabled="!canConfigure || archived || analysisMutation.isPending.value"
                aria-label="调用模型复核线索"
                @update:model-value="(value) => analysisMutation.mutate({ model_judgement_enabled: Boolean(value) })"
              />
            </label>

            <label class="flex items-start justify-between gap-3 rounded-md border border-border px-3.5 py-3">
              <span class="flex min-w-0 gap-3">
                <BookOpen :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
                <span class="min-w-0">
                  <span class="block text-[13px] font-medium text-foreground">法规知识召回</span>
                  <span class="mt-0.5 block text-xs leading-[1.55] text-muted-foreground">
                    按规则依据精确召回已发布法规；关闭后跳过两条知识检索路径。
                  </span>
                </span>
              </span>
              <Switch
                :model-value="settingsProject.knowledge_recall_enabled !== false"
                class="mt-0.5 shrink-0"
                :disabled="!canConfigure || archived || analysisMutation.isPending.value"
                aria-label="法规知识召回"
                @update:model-value="(value) => analysisMutation.mutate({ knowledge_recall_enabled: Boolean(value) })"
              />
            </label>

            <label class="flex items-start justify-between gap-3 rounded-md border border-border px-3.5 py-3">
              <span class="flex min-w-0 gap-3">
                <Globe :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
                <span class="min-w-0">
                  <span class="block text-[13px] font-medium text-foreground">允许本项目联网检索</span>
                  <span class="mt-0.5 block text-xs leading-[1.55] text-muted-foreground">
                    关闭后仅用本地材料与快照，缺失数据标为未分析。
                    <template v-if="network?.inherited">当前跟随全局策略（{{ network?.mode_name }}），改为关闭仅影响本项目。</template>
                    <template v-else-if="network">当前为本项目单独设置：{{ network.mode_name }}。项目设置不能宽于全局策略。</template>
                  </span>
                </span>
              </span>
              <Switch
                :model-value="isRestricted"
                class="mt-0.5 shrink-0"
                :disabled="!canConfigure || archived || networkMutation.isPending.value || policyQuery.isError.value"
                aria-label="允许这个项目联网检索"
                @update:model-value="(value) => networkMutation.mutate(value ? 'restricted' : 'offline')"
              />
            </label>

            <p class="flex items-start gap-1.5 text-xs leading-[1.6] text-muted-foreground">
              <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
              这些开关只影响后续分析，不改变已出的结论；需要重新分析时，请在项目页点击「重新分析」。
            </p>
          </div>
        </Panel>
      </div>

      <!-- 右栏：状态、成员、危险操作 -->
      <div class="flex flex-col gap-4">
        <Panel title="当前状态">
          <dl class="divide-y divide-border text-[13px]">
            <div class="flex items-baseline justify-between gap-3 py-2 first:pt-0">
              <dt class="shrink-0 text-muted-foreground">状态</dt>
              <dd class="flex items-center gap-2">
                <span class="text-foreground">{{ PROJECT_STATUS[detail.status] }}</span>
                <GradeBadge :grade="detail.grade" />
              </dd>
            </div>
            <div class="flex items-baseline justify-between gap-3 py-2">
              <dt class="shrink-0 text-muted-foreground">档案</dt>
              <dd class="text-foreground">{{ archived ? `已归档 · ${formatTime(detail.archived_at, false)}` : '进行中' }}</dd>
            </div>
            <div class="flex items-baseline justify-between gap-3 py-2 last:pb-0">
              <dt class="shrink-0 text-muted-foreground">材料与投标人</dt>
              <dd class="num text-foreground">{{ detail.document_count }} 份 · {{ detail.bidder_count }} 家</dd>
            </div>
          </dl>
        </Panel>

        <Panel title="规则模板" description="加载指定规则模板，避免不同项目规则开关相互冲突">
          <div class="grid gap-2">
            <Select v-model="form.rule_template_id" :disabled="!canConfigure || archived || saveInfo.isPending.value">
              <SelectTrigger class="h-9 w-full text-[13px]" aria-label="选择规则模板">
                <SelectValue placeholder="标准模板（全量规则）" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem v-if="!templates.length" value="builtin-standard">标准模板（全量规则）</SelectItem>
                <SelectItem v-for="item in templates" :key="item.id" :value="item.id">{{ item.name }}</SelectItem>
              </SelectContent>
            </Select>
            <p class="text-xs leading-[1.6] text-muted-foreground">保存项目信息后生效，仅影响下一次分析。管理员可在规则库用自然语言生成新模板。</p>
          </div>
        </Panel>

        <Panel title="项目成员" description="仅显示本项目相关人员">
          <p class="flex items-start gap-2 rounded-md bg-muted/50 px-3.5 py-3 text-xs leading-[1.6] text-muted-foreground">
            <Users :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
            经办人 {{ detail.owner }}；复核人按分组分配，组内任何人可以完成复核，没有逐级审批。
          </p>
        </Panel>

        <Panel v-if="canConfigure" title="归档与删除" description="归档可恢复；删除不可撤销">
          <div class="flex flex-col gap-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <p class="min-w-0 flex-1 text-[13px] leading-[1.65] text-muted-foreground">
                {{ archived ? '项目归档后只读；取消归档后可以继续上传材料与重新分析。' : '归档后项目转为只读，材料与设置都不能改，可随时取消归档。' }}
              </p>
              <Button variant="outline" size="sm" :disabled="archiveMutation.isPending.value" @click="archiveMutation.mutate(!archived)">
                <component :is="archived ? ArchiveRestore : Archive" :size="14" :stroke-width="1.75" aria-hidden="true" />
                {{ archived ? '取消归档' : '归档项目' }}
              </Button>
            </div>
            <div class="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
              <p class="min-w-0 flex-1 text-[13px] leading-[1.65] text-muted-foreground">
                删除会连同投标人档案、材料记录与原文件一起清掉，不可恢复。
              </p>
              <Button variant="outline" size="sm" class="border-grade-high-border text-grade-high hover:bg-grade-high-bg hover:text-grade-high" @click="deleteOpen = true">
                <Trash2 :size="14" :stroke-width="1.75" aria-hidden="true" />
                删除项目
              </Button>
            </div>
          </div>
        </Panel>
      </div>
    </div>

    <!-- 删除确认：要求输入项目名 -->
    <Dialog v-model:open="deleteOpen">
      <DialogContent class="sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle>删除项目</DialogTitle>
          <DialogDescription>这一步不可撤销。请先看清会删掉什么、保留什么。</DialogDescription>
        </DialogHeader>
        <div class="flex flex-col gap-3">
          <ul class="flex flex-col gap-2 rounded-md bg-muted/60 px-4 py-3 text-[13px] leading-[1.7] text-foreground">
            <li>· 项目信息、投标人档案、材料记录与原文件（{{ detail.document_count }} 份）全部删除；</li>
            <li>· 历次分析的线索、关联组、复核记录一并删除；</li>
            <li>· 已导出到本地的报告文件不受影响；沉淀进知识库的材料不会自动删。</li>
          </ul>
          <div class="grid gap-1.5">
            <Label for="confirm-delete" class="text-[13px]">请输入项目名称确认：<span class="font-medium text-foreground">{{ detail.name }}</span></Label>
            <Input id="confirm-delete" v-model="confirmName" class="h-10" placeholder="与项目名称完全一致" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="deleteOpen = false">取消</Button>
          <Button variant="destructive" :disabled="!canDelete || removeMutation.isPending.value" @click="removeMutation.mutate()">
            {{ removeMutation.isPending.value ? '正在删除…' : '确认删除' }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
