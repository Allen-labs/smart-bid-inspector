<script setup lang="ts">
/**
 * 项目设置：这次分析怎么跑，以及项目本身的信息。
 *
 * 三个「开不开」都在这一个地方，都在项目上，都真的影响下一次分析：
 * - 模型研判：关掉后只用规则比对，报告里注明“未送模型”；
 * - 联网检索：项目可以比全局策略更严（离线 / 受限），不能更宽；
 * - 智能体：本次项目的助手是否带上这个项目的线索作为上下文。
 * 这三项以前散在检索平台与智能体页，用户找不到——它们本来就是“项目分析时”的开关。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CircleAlert, Cpu, Globe, Bot, Users } from '@lucide/vue'
import { computed } from 'vue'
import { toast } from 'vue-sonner'

import Panel from '@/components/common/Panel.vue'
import GradeBadge from '@/components/common/GradeBadge.vue'
import { Switch } from '@/components/ui/switch'
import { useProject } from '@/composables/useData'
import { errorText } from '@/lib/api'
import { networkApi } from '@/lib/api/external'
import { projectsApi } from '@/lib/api/project'
import { formatTime } from '@/lib/format'
import { PROJECT_STATUS, industryName } from '@/lib/grades'

const props = defineProps<{ projectId: string }>()
const queryClient = useQueryClient()
const project = useProject(() => props.projectId)
const detail = computed(() => project.data.value)

const policyQuery = useQuery({
  queryKey: computed(() => ['project', props.projectId, 'network-policy']),
  queryFn: () => networkApi.getProject(props.projectId),
  enabled: computed(() => Boolean(props.projectId)),
  retry: false,
})

const network = computed(() => policyQuery.data.value)

/** 模型研判开关：项目级字段，PATCH 立即写库 */
const modelMutation = useMutation({
  mutationFn: (enabled: boolean) =>
    projectsApi.update(props.projectId, { model_judgement_enabled: enabled } as never),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['project', props.projectId] })
    toast.success('已保存；下一次分析按这个设置执行')
  },
  onError: (error) => toast.error('没有保存成功', { description: errorText(error) }),
})

/** 联网策略：项目只能更严，不能更宽 */
const networkMutation = useMutation({
  mutationFn: (mode: 'offline' | 'restricted') => networkApi.updateProject(props.projectId, { mode }),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['project', props.projectId, 'network-policy'] })
    toast.success('已保存；项目的联网策略不能比全局更宽')
  },
  onError: (error) => toast.error('没有保存成功', { description: errorText(error) }),
})

const isRestricted = computed(() => network.value?.mode !== 'offline')
</script>

<template>
  <div v-if="detail" class="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
    <!-- 分析开关 -->
    <Panel title="这次分析怎么跑" description="三项都在这个项目上，保存后下一次分析立即按它执行；已经出过的结论不变">
      <div class="grid gap-3">
        <label class="flex items-start justify-between gap-4 rounded-md border border-border px-4 py-3.5">
          <span class="flex min-w-0 gap-3">
            <Cpu :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
            <span class="min-w-0">
              <span class="block text-[13px] font-medium text-foreground">用模型研判线索</span>
              <span class="mt-0.5 block text-xs leading-[1.65] text-muted-foreground">
                打开时，规则比对出的弱信号与需排除公共素材的线索会送模型再判一次，规则等级与模型意见并排留痕。
                关掉只跑规则比对——更快、更省调用，报告里写明“未送模型”。
              </span>
            </span>
          </span>
          <Switch
            :model-value="detail.model_judgement_enabled !== false"
            class="mt-0.5 shrink-0"
            aria-label="用模型研判线索"
            @update:model-value="(value) => modelMutation.mutate(Boolean(value))"
          />
        </label>

        <label class="flex items-start justify-between gap-4 rounded-md border border-border px-4 py-3.5">
          <span class="flex min-w-0 gap-3">
            <Globe :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
            <span class="min-w-0">
              <span class="block text-[13px] font-medium text-foreground">允许这个项目联网检索</span>
              <span class="mt-0.5 block text-xs leading-[1.65] text-muted-foreground">
                关掉后这个项目只用本地材料与快照，缺的数据在结果里标成未分析。
                <template v-if="network?.inherited">现在跟随全局策略（{{ network?.mode_name }}），改成关闭只影响这个项目。</template>
                <template v-else>现在是项目单独设置：{{ network?.mode_name }}。项目只能比全局更严。</template>
              </span>
            </span>
          </span>
          <Switch
            :model-value="isRestricted"
            class="mt-0.5 shrink-0"
            :disabled="networkMutation.isPending.value || policyQuery.isError.value"
            aria-label="允许这个项目联网检索"
            @update:model-value="(value) => networkMutation.mutate(value ? 'restricted' : 'offline')"
          />
        </label>

        <div class="flex items-start justify-between gap-4 rounded-md border border-dashed border-border px-4 py-3.5">
          <span class="flex min-w-0 gap-3">
            <Bot :size="16" :stroke-width="1.75" class="mt-0.5 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span class="min-w-0">
              <span class="block text-[13px] font-medium text-foreground">智能体带上这个项目的上下文</span>
              <span class="mt-0.5 block text-xs leading-[1.65] text-muted-foreground">
                默认为打开：在项目页问助手，它会读这个项目的线索、材料、知识库再回答。
                在项目页之外提问时不带项目上下文。
              </span>
            </span>
          </span>
          <Switch :model-value="true" disabled class="mt-0.5 shrink-0" aria-label="智能体带上这个项目的上下文" />
        </div>

        <p class="flex items-start gap-1.5 text-xs leading-[1.6] text-muted-foreground">
          <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          这些开关只影响分析怎么跑，不改已经出过的结论；要重新分析请在项目页点「重新分析」。
        </p>
      </div>
    </Panel>

    <!-- 项目信息 -->
    <div class="flex flex-col gap-4">
      <Panel title="项目信息" description="名称与采购方式在项目里维护；行业与分组由领域包决定">
        <dl class="divide-y divide-border text-[13px]">
          <div class="flex items-baseline justify-between gap-3 py-2 first:pt-0">
            <dt class="shrink-0 text-muted-foreground">项目名称</dt>
            <dd class="min-w-0 text-right font-medium text-foreground">{{ detail.name }}</dd>
          </div>
          <div class="flex items-baseline justify-between gap-3 py-2">
            <dt class="shrink-0 text-muted-foreground">行业</dt>
            <dd class="text-foreground">{{ industryName(detail.industry, detail.industry_name) }}</dd>
          </div>
          <div class="flex items-baseline justify-between gap-3 py-2">
            <dt class="shrink-0 text-muted-foreground">采购方式</dt>
            <dd class="text-foreground">{{ detail.procurement_mode }}</dd>
          </div>
          <div class="flex items-baseline justify-between gap-3 py-2">
            <dt class="shrink-0 text-muted-foreground">经办人</dt>
            <dd class="text-foreground">{{ detail.owner }}</dd>
          </div>
          <div class="flex items-baseline justify-between gap-3 py-2">
            <dt class="shrink-0 text-muted-foreground">状态</dt>
            <dd class="flex items-center gap-2">
              <span class="text-foreground">{{ PROJECT_STATUS[detail.status] }}</span>
              <GradeBadge :grade="detail.grade" />
            </dd>
          </div>
          <div class="flex items-baseline justify-between gap-3 py-2 last:pb-0">
            <dt class="shrink-0 text-muted-foreground">创建时间</dt>
            <dd class="num text-foreground">{{ formatTime(detail.created_at, false) }}</dd>
          </div>
        </dl>
      </Panel>

      <Panel title="项目成员" description="成员与数据范围在配置页维护，这里只看这个项目的人">
        <p class="flex items-start gap-2 rounded-md bg-muted/50 px-3.5 py-3 text-xs leading-[1.6] text-muted-foreground">
          <Users :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          经办人 {{ detail.owner }}；复核人按分组分配，组内任何人可以完成复核，没有逐级审批。
        </p>
      </Panel>
    </div>
  </div>
</template>
