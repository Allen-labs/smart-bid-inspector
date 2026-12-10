<script setup lang="ts">
/**
 * 登录页的主视觉：一块深色示波屏，自上而下四层。
 *   标志与品类 → 核心标题 → 一场正在进行的分析 → 四个库与全链路。
 * 核心标题是全站对“这个产品是什么”的唯一说法：登录页、介绍材料、文档封面都用它。
 * 慧眼金只点在两处：标题的后半句和“智能体”一项——这个产品的智能就落在这里。
 * 屏上不出现公司名、人名、项目名。
 */
import BrandMark from '@/components/brand/BrandMark.vue'
import LoginAnalysis from '@/components/login/LoginAnalysis.vue'

/** 三库一体、智能体牵头：每一项回答用户的一个问题 */
const CHAIN = [
  { title: '规则库', desc: '机器怎么判' },
  { title: '知识库', desc: '依据是什么' },
  { title: '实体图谱', desc: '谁和谁有关' },
  { title: '智能体', desc: '把线索讲成结论' },
  { title: '全网检索', desc: '公开信息补证' },
  { title: '全链路留痕', desc: '条条回到原文' },
]
</script>

<template>
  <aside class="scope relative hidden overflow-y-auto xl:block" aria-label="慧眼识标产品介绍">
    <div class="scope-aurora" aria-hidden="true" />

    <div class="relative z-10 flex min-h-full flex-col justify-center px-14 py-12 2xl:px-20">
      <header class="shrink-0">
        <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
          <BrandMark :size="40" compact bare on-dark />
          <span class="text-[17px] font-semibold tracking-[0.06em] text-ink-text">慧眼识标</span>
          <span class="rounded-full border border-white/12 px-2.5 py-0.5 text-[12px] tracking-[0.06em] text-ink-text-dim">
            招投标围标串标智能风险分析系统
          </span>
        </div>
        <h1 class="mt-9 text-[clamp(40px,3.7vw,60px)] leading-[1.12] font-semibold tracking-[-0.01em] text-ink-text">
          看得见关联<br />
          <span class="text-gold-bright">回得去原文</span>
        </h1>
        <p class="mt-5 max-w-[34em] text-[14.5px] leading-[1.9] text-ink-text-dim">
          规则库、知识库、实体图谱与智能体协同分析。每一条线索都能定位到原件，每一环推理都留痕可查。
        </p>
      </header>

      <LoginAnalysis class="mt-9 shrink-0" />

      <section class="mt-9 shrink-0 border-t border-white/8 pt-6" aria-label="能力构成">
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
/* 屏上两束极淡的光：右上偏青、左下偏蓝，各不到一成的透明；再加一束极淡的暖光托住标题 */
.scope-aurora {
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    radial-gradient(46% 34% at 86% 30%, rgba(56, 214, 245, 0.08), transparent 70%),
    radial-gradient(44% 30% at 10% 18%, rgba(230, 189, 104, 0.07), transparent 72%),
    radial-gradient(50% 36% at 4% 100%, rgba(84, 124, 235, 0.07), transparent 72%);
}
</style>
