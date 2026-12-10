<script setup lang="ts">
/**
 * 智能体近况：近几天的活动量（参与分析、模型参与、项目级智能研判、模型调用、知识检索）
 * 加两枚真实的能力状态（模型服务、全网检索）。数字与状态都来自接口，不写死。
 * 全站只有这一块用慧眼金——它是智能体的产出与活动。
 */
import { ArrowRight } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import BrandMark from '@/components/brand/BrandMark.vue'
import StatusPill from '@/components/common/StatusPill.vue'
import CountUp from '@/components/viz/CountUp.vue'
import type { OverviewAgentActivity } from '@/lib/types/overview'

const props = defineProps<{ agent: OverviewAgentActivity }>()

/** 五个活动量：label 是说法，value 是接口的数。总览会定时刷新，这里跟着重算 */
const stats = computed(() => [
  { label: '参与分析', value: props.agent.runs },
  { label: '模型参与', value: props.agent.runs_with_model },
  { label: '项目级智能研判', value: props.agent.synthesised },
  { label: '模型调用', value: props.agent.model_calls },
  { label: '知识检索', value: props.agent.retrievals },
])

/** 模型服务：配置了就说已接通哪个模型，没配置就说未配置 */
const modelStatus = computed(() => (props.agent.model_configured ? 'ok' : 'unknown'))
const modelLabel = computed(() => {
  if (!props.agent.model_configured) return '未配置'
  const name = [props.agent.model_label, props.agent.model].filter(Boolean).join(' · ')
  return `已接通 ${name || '模型服务'}`
})
/** 全网检索：可用或不可用，不猜原因 */
const searchStatus = computed(() => (props.agent.web_search_available ? 'ok' : 'degraded'))
const searchLabel = computed(() => (props.agent.web_search_available ? '可用' : '不可用'))
</script>

<template>
  <section class="panel border-gold-border bg-gold-soft" data-agent-pulse aria-label="智能体近况">
    <div class="flex flex-col gap-5 p-5 lg:flex-row lg:items-center lg:gap-8">
      <!-- 左：标志与一句话说明。标志只留眼睛，名字由这里的标题说 -->
      <div class="flex min-w-0 items-center gap-3.5 lg:max-w-[360px]">
        <BrandMark :size="44" compact animate="working" />
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2 class="text-[15px] leading-[1.35] font-semibold tracking-[0.01em] text-foreground">智能体近况</h2>
            <span class="num text-xs text-gold-strong">近 {{ agent.period_days }} 天</span>
          </div>
          <p class="mt-1 text-xs leading-[1.6] text-muted-foreground">
            每条结论都能回到线索与原文。
            <RouterLink to="/agent" class="ml-1 inline-flex items-center gap-0.5 font-medium text-gold-strong transition-colors duration-150 hover:text-gold">
              看看智能体
              <ArrowRight :size="12" :stroke-width="1.75" aria-hidden="true" />
            </RouterLink>
          </p>
        </div>
      </div>

      <!-- 右：活动量与能力状态 -->
      <div class="flex min-w-0 flex-1 flex-col gap-3 lg:border-l lg:border-gold-border lg:pl-8">
        <div class="grid grid-cols-2 gap-y-4 sm:grid-cols-3 xl:grid-cols-5">
          <div v-for="stat in stats" :key="stat.label" class="flex min-w-0 flex-col gap-1">
            <span class="truncate text-xs text-muted-foreground">{{ stat.label }}</span>
            <span class="flex items-baseline gap-1">
              <span class="num text-kpi font-semibold tracking-tight text-gold-strong">
                <CountUp :value="stat.value" />
              </span>
              <span class="text-xs text-foreground-3">次</span>
            </span>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-gold-border pt-3">
          <span class="flex items-center gap-2 text-xs text-muted-foreground">
            模型服务
            <StatusPill :status="modelStatus" :label="modelLabel" />
          </span>
          <span class="flex items-center gap-2 text-xs text-muted-foreground">
            全网检索
            <StatusPill :status="searchStatus" :label="searchLabel" />
          </span>
        </div>
      </div>
    </div>
  </section>
</template>
