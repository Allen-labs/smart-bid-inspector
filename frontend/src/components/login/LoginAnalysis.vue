<script setup lang="ts">
/**
 * 登录页主视觉里的一场分析：左边材料被逐份扫描，命中的那几行亮起，信号汇入右边的关系网络。
 *
 * 这是产品的一张自画像：材料 → 线索 → 关联 → 研判。扫描线、亮行、信号点共用一个 7.2 秒的周期，
 * 用同一套关键帧对齐，所以看上去是“扫到那里、线亮了、点飞出去”，而不是各动各的。
 * 全部是 CSS 动画与 CSS 路径（offset-path），系统的“减少动态效果”能一并关掉。
 * 屏上不出现公司名、人名、项目名。
 */
import BrandMark from '@/components/brand/BrandMark.vue'
import LoginNetwork from '@/components/login/LoginNetwork.vue'
import type { ScopeScenario } from '@/components/login/scopeGraphs'
import { ref } from 'vue'

const scenario = ref<ScopeScenario | null>(null)

/** 两幕各有一句研判。只说事实与建议，不下结论。 */
const VERDICT: Record<ScopeScenario['key'], string> = {
  grouped: 'A 与 B 的投标文件由同一账户制作、使用同一把加密锁，线索相互印证，建议优先复核这一组。',
  clean: '九类已查，五家投标人各自独立，已查范围内未见异常。',
}

const toneClass = (tone: ScopeScenario['statusTone']) =>
  tone === 'high' ? 'text-scope-high' : tone === 'suspect' ? 'text-scope-suspect' : 'text-scope-ok'

/** 左侧的材料：招标文件与三家投标文件。A、B 之间有线索，所以它们的第二行会被点亮 */
const DOCS = [
  { title: '招标文件', hot: false },
  { title: '投标文件 A', hot: true },
  { title: '投标文件 B', hot: true },
  { title: '投标文件 C', hot: false },
] as const
</script>

<template>
  <div class="scene relative overflow-hidden rounded-screen border border-ink-border bg-ink-2/60">
    <!-- 右上角：这一幕的结论。颜色、圆点、文字三重编码 -->
    <p class="absolute top-3.5 right-4 z-10 flex items-center gap-2 text-[12px] tracking-[0.02em] text-ink-text-dim">
      <span
        v-if="scenario"
        class="size-1.5 rounded-full"
        :style="{ background: `var(--scope-${scenario.statusTone})` }"
        aria-hidden="true"
      />
      <span v-if="scenario" :class="toneClass(scenario.statusTone)">{{ scenario.status }}</span>
    </p>

    <div class="grid grid-cols-[38fr_62fr] items-center gap-2 p-4 pr-3 sm:p-5">
      <!-- 材料 -->
      <div class="stack relative" aria-hidden="true">
        <div v-for="(doc, index) in DOCS" :key="doc.title" class="doc" :class="{ hot: doc.hot }" :style="{ '--i': index }">
          <p class="doc-title">{{ doc.title }}</p>
          <span class="doc-line w-[88%]" />
          <span class="doc-line w-[68%]" :class="{ hit: doc.hot }" :style="{ '--i': index }" />
          <span class="doc-line w-[78%]" />
        </div>
        <span class="beam" />
      </div>

      <!-- 信号：从材料汇入关系网络 -->
      <svg class="signals pointer-events-none absolute inset-0 h-full w-full" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <circle class="signal" r="0.7" />
        <circle class="signal signal-2" r="0.55" />
        <circle class="signal signal-3" r="0.55" />
      </svg>

      <!-- 关系网络 -->
      <div class="relative">
        <LoginNetwork class="h-[clamp(200px,27vh,300px)] w-full" active @change="scenario = $event" />
      </div>
    </div>

    <!-- 研判：这只眼睛在工作，下面是它给出的一句话 -->
    <div class="relative flex items-center gap-3 border-t border-white/8 px-5 py-3">
      <BrandMark :size="24" compact bare on-dark animate="working" />
      <p class="min-w-0 flex-1 text-[13px] leading-[1.7] text-ink-text">
        <span class="mr-2 text-[11.5px] tracking-[0.12em] text-gold-bright">智能研判</span>
        <span :key="scenario?.key ?? 'grouped'" class="verdict-text">{{ VERDICT[scenario?.key ?? 'grouped'] }}</span>
      </p>
    </div>
  </div>
</template>

<style scoped>
/* ---------- 材料 ---------- */
.stack {
  padding: 10px 4px 10px 10px;
}
.doc {
  position: relative;
  margin-top: -12px;
  padding: 11px 12px 12px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 8px;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.07), rgba(255, 255, 255, 0.03));
  box-shadow: 0 10px 24px -16px rgba(0, 0, 0, 0.8);
  transform: translateX(calc(var(--i) * 5px));
}
.doc:first-child {
  margin-top: 0;
}
.doc-title {
  margin-bottom: 9px;
  font-size: 11.5px;
  line-height: 1;
  color: var(--ink-text-dim);
}
.doc-line {
  display: block;
  height: 4px;
  margin-top: 7px;
  border-radius: 2px;
  background: rgba(255, 255, 255, 0.14);
}
/* 被扫到的行：亮成慧眼金，停一会儿再暗回去 */
.doc-line.hit {
  animation: line-hit 7.2s var(--ease-out) infinite;
  animation-delay: calc(var(--i) * 120ms);
}
/* 扫描线：自上而下走一遍，到底后停住再回到顶 */
.beam {
  position: absolute;
  left: 6px;
  right: 0;
  top: 0;
  height: 2px;
  border-radius: 2px;
  background: linear-gradient(90deg, transparent, var(--gold-bright) 35%, #fff 50%, var(--gold-bright) 65%, transparent);
  box-shadow: 0 0 14px rgba(230, 189, 104, 0.6);
  opacity: 0;
  animation: beam-scan 7.2s cubic-bezier(0.55, 0.1, 0.45, 0.9) infinite;
}

/* ---------- 信号 ---------- */
.signal {
  fill: var(--gold-bright);
  opacity: 0;
  filter: drop-shadow(0 0 4px rgba(230, 189, 104, 0.8));
  offset-path: path('M 34 42 C 46 30, 52 30, 60 36');
  animation: signal-fly 7.2s var(--ease-out) infinite;
}
.signal-2 {
  offset-path: path('M 34 52 C 48 52, 54 58, 62 64');
  animation-delay: 180ms;
}
.signal-3 {
  fill: var(--signal);
  filter: drop-shadow(0 0 4px rgba(56, 214, 245, 0.8));
  offset-path: path('M 34 62 C 46 72, 56 70, 64 56');
  animation-delay: 360ms;
}

/* ---------- 研判文字 ---------- */
.verdict-text {
  animation: verdict-in 480ms var(--ease-out) both;
}

@keyframes beam-scan {
  0% {
    top: 2%;
    opacity: 0;
  }
  6% {
    opacity: 1;
  }
  46% {
    top: 98%;
    opacity: 1;
  }
  52%,
  100% {
    top: 98%;
    opacity: 0;
  }
}
@keyframes line-hit {
  0%,
  30% {
    background: rgba(255, 255, 255, 0.14);
    box-shadow: none;
  }
  36% {
    background: var(--gold-bright);
    box-shadow: 0 0 10px rgba(230, 189, 104, 0.65);
  }
  86% {
    background: var(--gold-bright);
    box-shadow: 0 0 10px rgba(230, 189, 104, 0.35);
  }
  100% {
    background: rgba(255, 255, 255, 0.14);
    box-shadow: none;
  }
}
@keyframes signal-fly {
  0%,
  34% {
    offset-distance: 0%;
    opacity: 0;
  }
  40% {
    opacity: 1;
  }
  62% {
    offset-distance: 100%;
    opacity: 0.9;
  }
  68%,
  100% {
    offset-distance: 100%;
    opacity: 0;
  }
}
@keyframes verdict-in {
  from {
    opacity: 0;
    transform: translateY(3px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
</style>
