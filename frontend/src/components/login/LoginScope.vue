<script setup lang="ts">
/**
 * 登录页的主视觉：一块深色示波屏，自上而下三层。
 *   标志与品类 → 一句定位 → 一场正在进行的分析 → 六个组成。
 * 定位句是全站对“这个产品做什么”的唯一说法：登录页、介绍材料、文档封面都用它。
 * 版面按三段分布（上：标志与定位；中：分析场景；下：六个组成），整屏不滚动，高度不够时只压缩留白。
 * 屏上不出现公司名、人名、项目名。
 */
import BrandMark from '@/components/brand/BrandMark.vue'
import LoginAnalysis from '@/components/login/LoginAnalysis.vue'

/** 三库一体、智能体牵头：每一项写清它在分析里承担什么 */
const CHAIN = [
  { title: '规则库', desc: '55 条比对规则' },
  { title: '知识库', desc: '115 条法规原文' },
  { title: '实体图谱', desc: '股权、人员与地址' },
  { title: '智能体', desc: '逐条意见与依据' },
  { title: '全网检索', desc: '公开信息补证' },
  { title: '全链路留痕', desc: '每一步可追溯' },
]
</script>

<template>
  <aside class="scope relative hidden h-dvh overflow-hidden xl:block" aria-label="慧眼识标产品介绍">
    <div class="scope-aurora" aria-hidden="true" />

    <div class="relative z-10 flex h-full flex-col justify-between px-14 py-[clamp(28px,5vh,56px)] 2xl:px-20">
      <header class="shrink-0">
        <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
          <BrandMark :size="40" compact bare on-dark />
          <span class="text-[20px] font-semibold tracking-[0.06em] text-ink-text">慧眼识标</span>
          <span class="rounded-full border border-white/12 px-2.5 py-0.5 text-[12px] tracking-[0.06em] text-ink-text-dim">
            招投标围标串标智能风险分析系统
          </span>
        </div>
        <!-- 定位句：一句讲清这个系统靠什么、做到什么，不再用口号 -->
        <p class="mt-6 max-w-[27em] text-[clamp(19px,1.55vw,25px)] leading-[1.62] font-medium tracking-[0.01em] text-ink-text">
          通过规则库、知识库、实体图谱与<span class="font-semibold text-gold-bright">智能体</span>协同分析，<br />
          全链路追踪异常和风险
        </p>
      </header>

      <LoginAnalysis class="my-[clamp(20px,3.4vh,36px)] shrink" />

      <section class="shrink-0 border-t border-white/8 pt-5" aria-label="能力构成">
        <ol class="grid grid-cols-6 gap-x-5">
          <li v-for="(item, index) in CHAIN" :key="item.title" class="min-w-0">
            <p class="num text-[11px] tracking-[0.14em] text-ink-text-dim/60">{{ String(index + 1).padStart(2, '0') }}</p>
            <p
              class="mt-1.5 whitespace-nowrap text-[13.5px] font-medium tracking-[0.02em]"
              :class="item.title === '智能体' ? 'text-gold-bright' : 'text-ink-text'"
            >
              {{ item.title }}
            </p>
            <p class="mt-0.5 whitespace-nowrap text-[11.5px] leading-[1.55] text-ink-text-dim">{{ item.desc }}</p>
          </li>
        </ol>
      </section>
    </div>
  </aside>
</template>

<style scoped>
/* 屏上两束极淡的光：右上偏青、左下偏蓝，托住整块屏；不加格线 */
.scope-aurora {
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    radial-gradient(46% 34% at 86% 30%, rgba(56, 214, 245, 0.07), transparent 70%),
    radial-gradient(44% 30% at 10% 18%, rgba(230, 189, 104, 0.055), transparent 72%),
    radial-gradient(50% 36% at 4% 100%, rgba(84, 124, 235, 0.07), transparent 72%);
}
</style>
