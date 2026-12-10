<script setup lang="ts">
/**
 * 模型服务：按配置组管理，一组就是一套完整接入。
 *
 * 一组里可以有多个提供方（多家网关/内网模型），每个提供方下多个模型；
 * 本组有自己的路由（哪类任务先试哪个模型）与限流。
 * 密钥只在本机保存，界面只显示末四位；「查一次」是真发一个极小请求。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import {
  Check,
  CircleAlert,
  Cpu,
  KeyRound,
  LoaderCircle,
  Plug,
  PlugZap,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
} from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import ErrorNotice from '@/components/common/ErrorNotice.vue'
import Panel from '@/components/common/Panel.vue'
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
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { useAuth } from '@/composables/useAuth'
import { errorText } from '@/lib/api'
import { modelsApi } from '@/lib/api/models'

const auth = useAuth()
const canConfigure = computed(() => auth.has('user.manage'))
const queryClient = useQueryClient()

const selected = ref<string | undefined>(undefined)

const settings = useQuery({
  queryKey: computed(() => ['models', 'settings', selected.value ?? '']),
  queryFn: () => modelsApi.get(selected.value),
  retry: false,
})

const data = computed(() => settings.data.value)

/** 提供方的展示名：配置里的名字是程序标识，界面上一律换成中文 */
const PROVIDER_LABEL: Record<string, string> = {
  primary: '主用提供方',
  backup: '备用提供方',
  secondary: '备用提供方',
  default: '默认提供方',
}
const providerLabel = (provider: { name: string }): string => PROVIDER_LABEL[provider.name] ?? '模型提供方'

/** 模型在组内的角色：main / backup 是程序标识，界面写中文 */
const MODEL_LABEL: Record<string, string> = { main: '主模型', backup: '备用模型' }
const modelLabel = (id: string): string => MODEL_LABEL[id] ?? id

/** 提供方声明支持的能力：键是协议名，界面换成看得懂的说法 */
const CAPABILITY_LABEL: Record<string, string> = {
  json_schema: '结构化输出',
  tools: '工具调用',
  vision: '图像识别',
}
function capabilityText(supports: Record<string, boolean>): string {
  return Object.entries(supports)
    .filter(([, on]) => on)
    .map(([key]) => CAPABILITY_LABEL[key] ?? '')
    .filter(Boolean)
    .join(' · ')
}

function refresh() {
  void queryClient.invalidateQueries({ queryKey: ['models'] })
}

/** 表单：每个提供方一份草稿；密钥留空表示不改 */
const drafts = ref<
  Record<string, { base_url: string; model: string; api_key: string; timeout_s: number; enabled: boolean }>
>({})

watch(
  () => data.value?.providers,
  (providers) => {
    if (!providers) return
    const next: typeof drafts.value = {}
    for (const provider of providers) {
      next[provider.name] = {
        base_url: provider.base_url,
        model: provider.models[0]?.remote_name ?? provider.models[0]?.id ?? '',
        api_key: '',
        timeout_s: provider.timeout_s ?? 60,
        enabled: provider.enabled,
      }
    }
    drafts.value = next
  },
  { immediate: true },
)

/* ---------------- 配置组 ---------------- */

const activateMutation = useMutation({
  mutationFn: (name: string) => modelsApi.activateProfile(name),
  onSuccess: (result) => {
    selected.value = result.name
    refresh()
    toast.success(`已切换到「${result.label}」；下一次分析按这一组调用`)
  },
  onError: (error) => toast.error('切换失败', { description: errorText(error) }),
})

const profileDialog = ref(false)
const profileForm = ref({ name: '', label: '', description: '' })

const createProfileMutation = useMutation({
  mutationFn: () => modelsApi.createProfile(profileForm.value),
  onSuccess: (result) => {
    selected.value = result.name
    profileDialog.value = false
    profileForm.value = { name: '', label: '', description: '' }
    refresh()
    toast.success('配置组已新建，接着在组里加提供方')
  },
  onError: (error) => toast.error('新建失败', { description: errorText(error) }),
})

const deleteProfileMutation = useMutation({
  mutationFn: (name: string) => modelsApi.deleteProfile(name),
  onSuccess: (_result, name) => {
    if (selected.value === name) selected.value = undefined
    refresh()
    toast.success('已删除配置组')
  },
  onError: (error) => toast.error('删除失败', { description: errorText(error) }),
})

/* ---------------- 提供方 ---------------- */

const providerDialog = ref(false)
const providerForm = ref({ name: '', base_url: '', model_remote_name: '', api_key: '' })

const addProviderMutation = useMutation({
  mutationFn: () => modelsApi.addProvider({ ...providerForm.value, enabled: true }),
  onSuccess: () => {
    providerDialog.value = false
    providerForm.value = { name: '', base_url: '', model_remote_name: '', api_key: '' }
    refresh()
    toast.success('提供方已添加；记得点「查一次」验证能不能连通')
  },
  onError: (error) => toast.error('添加失败', { description: errorText(error) }),
})

const saveMutation = useMutation({
  mutationFn: (name: string) => {
    const draft = drafts.value[name]!
    return modelsApi.updateProvider(name, {
      base_url: draft.base_url,
      model_remote_name: draft.model,
      timeout_s: draft.timeout_s,
      enabled: draft.enabled,
      ...(draft.api_key.trim() ? { api_key: draft.api_key.trim() } : {}),
    })
  },
  onSuccess: (_result, name) => {
    refresh()
    if (drafts.value[name]) drafts.value[name]!.api_key = ''
    toast.success('已保存；下一次调用立即按新配置执行')
  },
  onError: (error) => toast.error('保存失败', { description: errorText(error) }),
})

const removeProviderMutation = useMutation({
  mutationFn: (name: string) => modelsApi.removeProvider(name, data.value?.name),
  onSuccess: () => {
    refresh()
    toast.success('已删除提供方')
  },
  onError: (error) => toast.error('删除失败', { description: errorText(error) }),
})

const probeMutation = useMutation({
  mutationFn: (name: string) => modelsApi.probe(data.value?.name, name),
  onSuccess: (result) => {
    if (result.ok) toast.success(result.message, { description: result.model ? `模型 ${result.model}` : undefined })
    else toast.error('连接失败', { description: result.message })
  },
  onError: (error) => toast.error('探测失败', { description: errorText(error) }),
})

const TASK_LABEL: Record<string, string> = {
  clause_judge: '条款判断',
  similarity_judge: '相似度判断',
  extraction: '招标要求提取',
  rating_explainer: '结论说明',
  vision_extract: '扫描件识别',
  assistant: '智能体问答',
  entity_extract: '实体识别',
  relation_infer: '关系推理',
}
</script>

<template>
      <div class="space-y-4">

      <!-- 配置组切换 -->
      <section class="panel px-4 py-3">
        <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span class="inline-flex items-center gap-1.5 text-[13px] font-semibold text-foreground">
            <Plug :size="14" :stroke-width="1.75" class="text-primary" aria-hidden="true" />
            配置组
          </span>
          <span class="text-xs text-muted-foreground">当前生效的那一组决定分析与问答怎么调模型</span>
          <div class="ml-auto flex flex-wrap items-center gap-1.5">
            <button
              v-for="profile in data?.profiles ?? []"
              :key="profile.name"
              type="button"
              class="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[12.5px] transition-colors"
              :class="profile.active
                ? 'border-primary bg-primary-soft font-medium text-primary'
                : 'border-border bg-card text-muted-foreground hover:border-line-strong hover:text-foreground'"
              @click="profile.active ? (selected = undefined) : activateMutation.mutate(profile.name)"
            >
              {{ profile.label }}
              <span v-if="profile.active" class="inline-flex items-center gap-0.5 text-[12px]">
                <Check :size="11" :stroke-width="2.2" aria-hidden="true" />
                生效中
              </span>
            </button>
            <Button v-if="canConfigure" size="xs" variant="outline" @click="profileDialog = true">
              <Plus :size="13" :stroke-width="1.75" aria-hidden="true" />
              新建组
            </Button>
          </div>
        </div>
      </section>

      <div v-if="settings.isPending.value" class="space-y-4">
        <Skeleton class="h-52 w-full" />
        <Skeleton class="h-40 w-full" />
      </div>
      <ErrorNotice v-else-if="settings.isError.value" :error="settings.error.value" @retry="settings.refetch()" />

      <template v-else-if="data">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 class="text-[15px] font-semibold text-foreground">{{ data.label }}</h2>
            <p class="mt-0.5 text-xs text-muted-foreground">{{ data.description || '—' }}</p>
          </div>
          <div class="flex items-center gap-2">
            <span v-if="data.active" class="rounded-full bg-primary-soft px-2 py-0.5 text-[12px] text-primary">当前生效</span>
            <Button v-if="canConfigure" size="xs" variant="outline" @click="providerDialog = true">
              <Plus :size="13" :stroke-width="1.75" aria-hidden="true" />
              添加提供方
            </Button>
            <Button
              v-if="canConfigure && data.profiles.length > 1"
              size="xs"
              variant="ghost"
              class="text-muted-foreground hover:text-destructive"
              @click="deleteProfileMutation.mutate(data.name)"
            >
              <Trash2 :size="13" :stroke-width="1.75" aria-hidden="true" />
              删除这一组
            </Button>
          </div>
        </div>

        <!-- 提供方 -->
        <Panel
          v-for="provider in data.providers"
          :key="provider.name"
          :title="providerLabel(provider)"
          :description="`${provider.type === 'openai_compatible' ? 'OpenAI 兼容接口' : provider.type} · 当前主模型 ${provider.models[0]?.remote_name || '未配置'}`"
        >
          <template #actions>
            <span
              class="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium"
              :class="provider.api_key_configured
                ? 'border-grade-ok-border bg-grade-ok-bg text-grade-ok'
                : 'border-grade-high-border bg-grade-high-bg text-grade-high'"
            >
              <span class="size-1.5 rounded-full bg-current" aria-hidden="true" />
              {{ provider.api_key_configured ? '密钥已配置' : '密钥未配置' }}
            </span>
          </template>

          <div class="grid gap-4">
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="grid gap-1.5">
                <Label :for="`${provider.name}-url`" class="text-[13px]">接口地址</Label>
                <Input :id="`${provider.name}-url`" v-model="drafts[provider.name]!.base_url" class="h-10" placeholder="https://gateway.example.com/v1" :disabled="!canConfigure" />
                <p class="text-xs leading-[1.6] text-muted-foreground">OpenAI 兼容地址；请求会发到「地址 + /chat/completions」。</p>
              </div>
              <div class="grid gap-1.5">
                <Label :for="`${provider.name}-model`" class="text-[13px]">主模型名</Label>
                <Input :id="`${provider.name}-model`" v-model="drafts[provider.name]!.model" class="h-10" placeholder="网关上的模型名" :disabled="!canConfigure" />
                <p class="text-xs leading-[1.6] text-muted-foreground">网关给的实际名字；这一家下共有 {{ provider.models.length }} 个模型。</p>
              </div>
            </div>

            <div class="grid gap-3 sm:grid-cols-[1fr_150px_130px]">
              <div class="grid gap-1.5">
                <Label :for="`${provider.name}-key`" class="text-[13px]">
                  访问密钥 <span class="font-normal text-muted-foreground">（留空表示不改）</span>
                </Label>
                <div class="relative">
                  <KeyRound :size="14" :stroke-width="1.75" class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                  <Input
                    :id="`${provider.name}-key`"
                    v-model="drafts[provider.name]!.api_key"
                    type="password"
                    class="h-10 pl-9"
                    :placeholder="provider.api_key_configured ? '已配置，粘贴新密钥可覆盖' : '粘贴网关密钥'"
                    autocomplete="new-password"
                    :disabled="!canConfigure"
                  />
                </div>
              </div>
              <div class="grid gap-1.5">
                <Label :for="`${provider.name}-timeout`" class="text-[13px]">单次超时（秒）</Label>
                <Input :id="`${provider.name}-timeout`" v-model.number="drafts[provider.name]!.timeout_s" type="number" min="1" max="600" class="h-10" :disabled="!canConfigure" />
              </div>
              <div class="grid gap-1.5">
                <Label class="text-[13px]">启用</Label>
                <div class="flex h-10 items-center rounded-md border border-border px-3">
                  <Switch v-model="drafts[provider.name]!.enabled" :disabled="!canConfigure" :aria-label="`启用 ${provider.name}`" />
                </div>
              </div>
            </div>

            <!-- 模型清单 -->
            <div v-if="provider.models.length" class="rounded-md border border-border">
              <p class="border-b border-border bg-muted/40 px-3.5 py-2 text-xs font-medium text-muted-foreground">
                这一家提供方下的模型
              </p>
              <ul class="divide-y divide-border">
                <li v-for="model in provider.models" :key="model.id" class="flex flex-wrap items-baseline justify-between gap-2 px-3.5 py-2">
                  <span class="min-w-0">
                    <span class="text-[13px] font-medium text-foreground">{{ modelLabel(model.id) }}</span>
                    <span class="num ml-2 text-xs text-muted-foreground">{{ model.remote_name }}</span>
                  </span>
                  <span class="text-xs text-muted-foreground">
                    {{ model.context_tokens ? `上下文 ${Math.round(model.context_tokens / 1000)}k` : '' }}
                    {{ model.supports ? capabilityText(model.supports) : '' }}
                  </span>
                </li>
              </ul>
            </div>

            <p class="flex items-start gap-1.5 text-xs leading-[1.65] text-muted-foreground">
              <ShieldCheck :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
              密钥加密后保存在本机密钥文件，配置文件里只记变量名；不上传到任何外部服务、不进日志、不回显。
            </p>

            <div class="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3.5">
              <p class="text-xs text-muted-foreground">
                支持能力：{{ provider.models[0]?.supports ? capabilityText(provider.models[0].supports) || '未探测' : '未探测' }}
              </p>
              <div class="flex items-center gap-2">
                <Button variant="outline" size="sm" :disabled="probeMutation.isPending.value" @click="probeMutation.mutate(provider.name)">
                  <LoaderCircle v-if="probeMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
                  <PlugZap v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
                  查一次
                </Button>
                <Button size="sm" :disabled="!canConfigure || saveMutation.isPending.value" @click="saveMutation.mutate(provider.name)">
                  <LoaderCircle v-if="saveMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
                  <Save v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
                  保存
                </Button>
                <Button
                  v-if="canConfigure"
                  variant="ghost"
                  size="sm"
                  class="text-muted-foreground hover:text-destructive"
                  @click="removeProviderMutation.mutate(provider.name)"
                >
                  <Trash2 :size="14" :stroke-width="1.75" aria-hidden="true" />
                </Button>
              </div>
            </div>
          </div>
        </Panel>

        <Panel v-if="!data.providers.length" title="这一组还没有提供方">
          <p class="text-[13px] leading-[1.7] text-muted-foreground">
            点击右上角「添加提供方」，填写接口地址与模型名；密钥可在添加时一并填写，也可稍后单独录入。
          </p>
        </Panel>

        <!-- 用在哪几件事上 -->
        <Panel title="模型用在哪几件事上" description="规则比对在前，模型只做这几件需要判断的事；按顺序尝试本组里的模型">
          <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div v-for="(chain, task) in data.routing" :key="task" class="rounded-md border border-border px-3.5 py-3">
              <p class="flex items-center gap-1.5 text-[13px] font-medium text-foreground">
                <Cpu :size="13" :stroke-width="1.75" class="text-primary" aria-hidden="true" />
                {{ TASK_LABEL[task] ?? task }}
              </p>
              <p class="mt-1.5 text-xs leading-[1.6] text-muted-foreground">
                按顺序尝试：{{ (chain as string[]).map(modelLabel).join(' → ') || '未配置' }}
              </p>
            </div>
          </div>
          <p class="mt-3 flex items-start gap-1.5 text-xs leading-[1.6] text-muted-foreground">
            <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
            一个模型连续失败会暂停调用，等冷却后自动恢复；全部不可用时退回规则结论，报告里如实标注“未送模型”。
          </p>
        </Panel>

        <p v-if="!canConfigure" class="text-xs text-muted-foreground">仅系统管理员可修改模型服务，当前页面为只读。</p>
      </template>
    </div>

    <!-- 新建配置组 -->
    <Dialog v-model:open="profileDialog">
      <DialogContent class="sm:max-w-[480px]">
        <DialogHeader>
          <DialogTitle>新建配置组</DialogTitle>
          <DialogDescription>一个配置组即一套完整接入：独立的提供方、模型与路由。创建后在该组内添加提供方。</DialogDescription>
        </DialogHeader>
        <div class="grid gap-3.5">
          <div class="grid gap-1.5">
            <Label for="pf-name" class="text-[13px]">标识（字母、数字、短横线）</Label>
            <Input id="pf-name" v-model="profileForm.name" class="h-10" placeholder="如 local、backup-gateway" />
          </div>
          <div class="grid gap-1.5">
            <Label for="pf-label" class="text-[13px]">显示名</Label>
            <Input id="pf-label" v-model="profileForm.label" class="h-10" placeholder="如 内网模型" />
          </div>
          <div class="grid gap-1.5">
            <Label for="pf-desc" class="text-[13px]">说明（可以不填）</Label>
            <Input id="pf-desc" v-model="profileForm.description" class="h-10" placeholder="这一组用在什么场景" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="profileDialog = false">取消</Button>
          <Button :disabled="!profileForm.name.trim() || !profileForm.label.trim() || createProfileMutation.isPending.value" @click="createProfileMutation.mutate()">
            <LoaderCircle v-if="createProfileMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            新建
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

    <!-- 添加提供方 -->
    <Dialog v-model:open="providerDialog">
      <DialogContent class="sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle>添加提供方</DialogTitle>
          <DialogDescription>一个提供方是一家网关或一个内网推理服务；填地址、模型名与密钥。</DialogDescription>
        </DialogHeader>
        <div class="grid gap-3.5">
          <div class="grid gap-1.5">
            <Label for="pv-name" class="text-[13px]">名称（字母、数字、短横线）</Label>
            <Input id="pv-name" v-model="providerForm.name" class="h-10" placeholder="如 main、backup" />
          </div>
          <div class="grid gap-1.5">
            <Label for="pv-url" class="text-[13px]">接口地址</Label>
            <Input id="pv-url" v-model="providerForm.base_url" class="h-10" placeholder="https://gateway.example.com/v1" />
          </div>
          <div class="grid gap-1.5">
            <Label for="pv-model" class="text-[13px]">主模型名</Label>
            <Input id="pv-model" v-model="providerForm.model_remote_name" class="h-10" placeholder="网关上的模型名" />
          </div>
          <div class="grid gap-1.5">
            <Label for="pv-key" class="text-[13px]">访问密钥（可以先不填）</Label>
            <Input id="pv-key" v-model="providerForm.api_key" type="password" class="h-10" placeholder="粘贴密钥；保存后只显示末四位" autocomplete="new-password" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="providerDialog = false">取消</Button>
          <Button
            :disabled="!providerForm.name.trim() || !providerForm.base_url.trim() || !providerForm.model_remote_name.trim() || addProviderMutation.isPending.value"
            @click="addProviderMutation.mutate()"
          >
            <LoaderCircle v-if="addProviderMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
            添加
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
</template>
