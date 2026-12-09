<script setup lang="ts">
/**
 * 登录页的主视觉：一块深色示波屏。
 * 结构只有四层：字标与标题 → 关系网络（两幕轮播）→ 五条能力 → 全链路与三个特性。
 * 颜色克制：整屏只有中性色 + 一处信号青；风险色只出现在两条可疑连线上。
 * 屏上不出现公司名、人名、项目名；节点是匿名的投标企业。
 */
import { ref } from 'vue'

import BrandMark from '@/components/brand/BrandMark.vue'
import LoginNetwork from '@/components/login/LoginNetwork.vue'
import { SCOPE_SCENARIOS, type ScopeScenario } from '@/components/login/scopeGraphs'

const scenario = ref<ScopeScenario>(SCOPE_SCENARIOS[0]!)

/** 五条能力：覆盖招标文件与投标文件两侧；说明统一六到八字，单行 */
const CAPABILITIES: Array<{ title: string; desc: string }> = [
  { title: '招标文件体检', desc: '排他条款逐条提示' },
  { title: '围标串标分析', desc: '九类特征逐项比对' },
  { title: '规则库与智能体', desc: '规则可查模型辅助' },
  { title: '全网检索', desc: '多源信息交叉核实' },
  { title: '全链路追踪', desc: '材料到报告可回溯' },
]

const CHAIN = ['离线本地', '规则库', '智能体', '全网检索', '人工复核']
const QUALITIES = ['安全合规', '简单易用', '高效智能']

const toneClass = (tone: ScopeScenario['statusTone']) =>
  tone === 'high' ? 'text-scope-high' : tone === 'suspect' ? 'text-scope-suspect' : 'text-scope-ok'
</script>

<template>
  <aside class="scope relative hidden overflow-hidden rounded-none xl:block" aria-label="慧眼识标产品介绍">
    <div class="scope-aurora" aria-hidden="true" />

    <div class="relative z-10 flex h-full flex-col justify-center px-20 py-12">
      <!-- 标志与主标题同一行，标题是产品名；下面是副标题与一行能力索引 -->
      <header class="shrink-0">
        <div class="flex items-center gap-4">
          <BrandMark :size="46" compact on-dark />
          <h1 class="text-[40px] leading-none font-semibold tracking-[0.01em] text-ink-text">慧眼识标</h1>
        </div>
        <p class="mt-4 text-[16px] leading-normal tracking-[0.04em] text-ink-text/85">围标串标风险分析</p>
        <p class="mt-3 text-[13px] leading-[1.9] tracking-[0.01em] text-ink-text-dim">
          招标文件体检 · 多家投标文件比对 · 复核留痕 · 报告成稿
        </p>
      </header>

      <!-- 关系网络 -->
      <section class="relative mt-7 flex shrink-0 flex-col">
        <div class="flex shrink-0 items-center gap-2.5 text-[11.5px] tracking-[0.06em]">
          <span class="text-ink-text-dim/70">关系网络</span>
          <span class="text-ink-text-dim/40" aria-hidden="true">/</span>
          <span :class="toneClass(scenario.statusTone)">{{ scenario.status }}</span>
        </div>
        <div class="mt-1 flex justify-center">
          <LoginNetwork class="h-[clamp(210px,30vh,330px)] w-full max-w-[min(780px,100%)]" active @change="scenario = $event" />
        </div>
      </section>

      <!-- 五条能力：编号 + 标题 + 一行说明，五列等宽对齐 -->
      <section class="mt-8 shrink-0 border-t border-white/8 pt-7">
        <div class="grid grid-cols-5 gap-x-7">
          <div v-for="(item, i) in CAPABILITIES" :key="item.title" class="min-w-0">
            <p class="text-[10.5px] tracking-[0.14em] text-ink-text-dim/60 tabular-nums">{{ String(i + 1).padStart(2, '0') }}</p>
            <p class="mt-2 whitespace-nowrap text-[13.5px] leading-[1.4] font-medium tracking-[0.02em] text-ink-text">{{ item.title }}</p>
            <p class="mt-1 whitespace-nowrap text-[11.5px] leading-[1.55] text-ink-text-dim">{{ item.desc }}</p>
          </div>
        </div>
      </section>

      <!-- 全链路与三个特性 -->
      <section class="mt-7 flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-t border-white/8 pt-5">
        <div class="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <template v-for="(step, i) in CHAIN" :key="step">
            <span class="text-[12px] tracking-[0.02em] text-ink-text/85">{{ step }}</span>
            <span v-if="i < CHAIN.length - 1" class="text-ink-text-dim/45" aria-hidden="true">/</span>
          </template>
        </div>
        <div class="ml-auto flex items-center gap-3 text-[11.5px] text-ink-text-dim">
          <template v-for="(item, i) in QUALITIES" :key="item">
            <span>{{ item }}</span>
            <span v-if="i < QUALITIES.length - 1" class="text-ink-text-dim/40" aria-hidden="true">·</span>
          </template>
        </div>
      </section>
    </div>
  </aside>
</template>

<style scoped>
/* 屏上两束极淡的光：左上偏蓝、右下偏青，各不到一成的透明 */
.scope-aurora {
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    radial-gradient(52% 38% at 84% 34%, rgba(56, 214, 245, 0.07), transparent 70%),
    radial-gradient(46% 34% at 6% 100%, rgba(84, 124, 235, 0.06), transparent 72%);
}
</style>
