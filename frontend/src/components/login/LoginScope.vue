<script setup lang="ts">
/**
 * 登录页左栏：品牌门面。
 * 品牌组合（大号字标）→ 双页对照主视觉（白底大卡）→ 六项能力（彩色图标块）。
 * 浅色底、细边框、克制配色；红色只出现在异常标签文字上。
 * 主权交付：按 2026-12-14 登录页定稿 1:1 移植到 Vue。
 */
import { Bot, BookOpen, Clock, Globe, Link as LinkIcon, SlidersHorizontal } from '@lucide/vue'
import { onBeforeUnmount, onMounted, ref } from 'vue'

const CHAIN = [
  { title: '规则库', desc: '55 条比对规则', icon: SlidersHorizontal, bg: '#edf1fd', fg: '#2f5bd8' },
  { title: '知识库', desc: '19 部法规 · 115 条原文', icon: BookOpen, bg: '#e6f5fb', fg: '#0b7a9c' },
  { title: '实体图谱', desc: '股权、人员与地址', icon: LinkIcon, bg: '#f1edfd', fg: '#6b46c1' },
  { title: '智能体', desc: '逐条意见与依据', icon: Bot, bg: '#fdf5e6', fg: '#a06a12' },
  { title: '全网检索', desc: '公开信息补证', icon: Globe, bg: '#e8f6ee', fg: '#0a7950' },
  { title: '全链路留痕', desc: '每一步可追溯', icon: Clock, bg: '#eef1f6', fg: '#46566b' },
]

/* 一处克制的检出动效：扫描线扫过 → 逐项点亮 → 结果标签，约 10 秒一轮 */
const root = ref<HTMLElement | null>(null)
let timer: number | undefined
let boot: number | undefined
let reduced = false

function play() {
  const el = root.value
  if (!el || reduced) return
  const nodes = el.querySelectorAll<HTMLElement>('[data-ev]')
  el.classList.remove('playing')
  void el.offsetWidth
  el.classList.add('playing')
  nodes.forEach((node) => {
    const d = node.getAttribute('data-ev')
    node.style.animationDelay =
      d === 'scan-ok'
        ? '0.35s'
        : d === 'ok'
          ? '1.75s'
          : d === 'scan'
            ? '2.1s'
            : d === 'risk'
              ? '4.3s'
              : `${2.7 + (Number(d) - 1) * 0.5}s`
  })
}

onMounted(() => {
  reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (reduced) {
    root.value?.querySelectorAll<HTMLElement>('[data-ev]').forEach((n) => {
      n.style.opacity = '1'
    })
    return
  }
  boot = window.setTimeout(play, 120)
  timer = window.setInterval(play, 10000)
})
onBeforeUnmount(() => {
  if (boot) window.clearTimeout(boot)
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <aside ref="root" class="lgp-hero" aria-label="慧眼识标产品介绍">
    <div class="lgp-brand">
      <svg width="42" height="42" viewBox="0 0 36 32" role="img" aria-label="慧眼识标" class="shrink-0">
        <g fill="none" stroke-linejoin="round" stroke-width="2.4">
          <path d="M16 7C12 4.5 8 4 3 5.5V26c5-1.5 9-1 13 1.5V7Z" stroke="#2447b8" />
          <path d="M20 7c4-2.5 8-3 13-1.5V26c-5-1.5-9-1-13 1.5V7Z" stroke="#91accd" />
        </g>
        <path d="M14 13h8v7h-8Z" fill="#38d6f5" />
      </svg>
      <div class="lgp-brand-t">
        <b>慧眼识标</b>
        <span>招投标围标串标智能风险分析系统</span>
      </div>
    </div>

    <figure class="lgp-witness">
      <svg class="lgp-witness-svg" viewBox="-12 -12 744 334" role="img" aria-label="两组投标文件对照：左侧一组未发现异常，右侧一组检出相同加密锁、账户与文字雷同等风险线索"><rect x="-12" y="-12" width="744" height="334" rx="18" fill="#ffffff"/><rect x="-11.5" y="-11.5" width="743" height="333" rx="17.5" fill="none" stroke="#e4e9f1"/><text x="94" y="20" text-anchor="middle" font-size="12" fill="#8b97a8">投标文件 A</text><text x="254" y="20" text-anchor="middle" font-size="12" fill="#8b97a8">投标文件 B</text><text x="466" y="20" text-anchor="middle" font-size="12" fill="#8b97a8">投标文件 C</text><text x="626" y="20" text-anchor="middle" font-size="12" fill="#8b97a8">投标文件 D</text><g><rect x="24" y="32" width="140" height="230" rx="10" fill="#f8fafd" stroke="#e4e9f1"/><rect x="38" y="46" width="18" height="18" rx="5" fill="#edf1fd"/><rect x="62" y="52" width="66" height="5" rx="2.5" fill="#c9d2e0"/><rect x="38" y="74" width="112" height="1" fill="#eef1f6"/><rect x="38" y="90" width="104" height="5" rx="2.5" fill="#dde3ec"/><rect x="38" y="115" width="92" height="5" rx="2.5" fill="#dde3ec"/><rect x="38" y="140" width="108" height="5" rx="2.5" fill="#dde3ec"/><rect x="38" y="165" width="96" height="5" rx="2.5" fill="#dde3ec"/><rect x="38" y="190" width="102" height="5" rx="2.5" fill="#dde3ec"/><rect x="38" y="215" width="88" height="5" rx="2.5" fill="#dde3ec"/><rect x="38" y="240" width="76" height="5" rx="2.5" fill="#dde3ec"/></g><g><rect x="184" y="32" width="140" height="230" rx="10" fill="#f8fafd" stroke="#e4e9f1"/><rect x="198" y="46" width="18" height="18" rx="5" fill="#edf1fd"/><rect x="222" y="52" width="66" height="5" rx="2.5" fill="#c9d2e0"/><rect x="198" y="74" width="112" height="1" fill="#eef1f6"/><rect x="198" y="90" width="104" height="5" rx="2.5" fill="#dde3ec"/><rect x="198" y="115" width="92" height="5" rx="2.5" fill="#dde3ec"/><rect x="198" y="140" width="108" height="5" rx="2.5" fill="#dde3ec"/><rect x="198" y="165" width="96" height="5" rx="2.5" fill="#dde3ec"/><rect x="198" y="190" width="102" height="5" rx="2.5" fill="#dde3ec"/><rect x="198" y="215" width="88" height="5" rx="2.5" fill="#dde3ec"/><rect x="198" y="240" width="76" height="5" rx="2.5" fill="#dde3ec"/></g><g><rect x="396" y="32" width="140" height="230" rx="10" fill="#f8fafd" stroke="#e4e9f1"/><rect x="410" y="46" width="18" height="18" rx="5" fill="#edf1fd"/><rect x="434" y="52" width="66" height="5" rx="2.5" fill="#c9d2e0"/><rect x="410" y="74" width="112" height="1" fill="#eef1f6"/><rect x="410" y="115" width="92" height="5" rx="2.5" fill="#dde3ec"/><rect x="410" y="140" width="108" height="5" rx="2.5" fill="#dde3ec"/><rect x="410" y="190" width="102" height="5" rx="2.5" fill="#dde3ec"/><rect x="410" y="215" width="88" height="5" rx="2.5" fill="#dde3ec"/><g data-ev="1"><rect x="405" y="85" width="122" height="19" rx="6" fill="#edf1fd" stroke="#2f5bd8" stroke-width="1.4"/><rect x="410" y="91" width="100" height="3" rx="1.5" fill="#2f5bd8"/></g><g data-ev="2"><rect x="405" y="160" width="122" height="19" rx="6" fill="#edf1fd" stroke="#2f5bd8" stroke-width="1.4"/><rect x="410" y="166" width="100" height="3" rx="1.5" fill="#2f5bd8"/></g><g data-ev="3"><rect x="405" y="235" width="122" height="19" rx="6" fill="#edf1fd" stroke="#2f5bd8" stroke-width="1.4"/><rect x="410" y="241" width="100" height="3" rx="1.5" fill="#2f5bd8"/></g></g><g><rect x="556" y="32" width="140" height="230" rx="10" fill="#f8fafd" stroke="#e4e9f1"/><rect x="570" y="46" width="18" height="18" rx="5" fill="#edf1fd"/><rect x="594" y="52" width="66" height="5" rx="2.5" fill="#c9d2e0"/><rect x="570" y="74" width="112" height="1" fill="#eef1f6"/><rect x="570" y="115" width="92" height="5" rx="2.5" fill="#dde3ec"/><rect x="570" y="140" width="108" height="5" rx="2.5" fill="#dde3ec"/><rect x="570" y="190" width="102" height="5" rx="2.5" fill="#dde3ec"/><rect x="570" y="215" width="88" height="5" rx="2.5" fill="#dde3ec"/><g data-ev="1"><rect x="565" y="85" width="122" height="19" rx="6" fill="#edf1fd" stroke="#2f5bd8" stroke-width="1.4"/><rect x="570" y="91" width="100" height="3" rx="1.5" fill="#2f5bd8"/></g><g data-ev="2"><rect x="565" y="160" width="122" height="19" rx="6" fill="#edf1fd" stroke="#2f5bd8" stroke-width="1.4"/><rect x="570" y="166" width="100" height="3" rx="1.5" fill="#2f5bd8"/></g><g data-ev="3"><rect x="565" y="235" width="122" height="19" rx="6" fill="#edf1fd" stroke="#2f5bd8" stroke-width="1.4"/><rect x="570" y="241" width="100" height="3" rx="1.5" fill="#2f5bd8"/></g></g><g data-ev="1"><path d="M538 92.5 H555" stroke="#2f5bd8" stroke-opacity=".45" stroke-width="1.4"/><circle cx="538" cy="92.5" r="3" fill="#2f5bd8"/><circle cx="555" cy="92.5" r="3" fill="#2f5bd8"/></g><g data-ev="2"><path d="M538 167.5 H555" stroke="#2f5bd8" stroke-opacity=".45" stroke-width="1.4"/><circle cx="538" cy="167.5" r="3" fill="#2f5bd8"/><circle cx="555" cy="167.5" r="3" fill="#2f5bd8"/></g><g data-ev="3"><path d="M538 242.5 H555" stroke="#2f5bd8" stroke-opacity=".45" stroke-width="1.4"/><circle cx="538" cy="242.5" r="3" fill="#2f5bd8"/><circle cx="555" cy="242.5" r="3" fill="#2f5bd8"/></g><g data-ev="ok"><rect x="109" y="274" width="130" height="38" rx="10" fill="#ffffff" stroke="#e4e9f1"/><rect x="121" y="283" width="20" height="20" rx="6" fill="#eaf7f0"/><path d="M126.5 293.4l3 3 5.5-6.4" stroke="#0a7950" stroke-width="1.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/><text x="151" y="298" font-size="13" font-weight="500" fill="#172238">未发现异常</text></g><g data-ev="risk"><rect x="441" y="274" width="210" height="38" rx="10" fill="#ffffff" stroke="#e4e9f1"/><rect x="453" y="283" width="20" height="20" rx="6" fill="#fdf2f1"/><path d="M463 288.5v6.5" stroke="#c53a2c" stroke-width="1.8" stroke-linecap="round"/><circle cx="463" cy="298.2" r="1.2" fill="#c53a2c"/><text x="483" y="298" font-size="13" font-weight="500" fill="#172238">检出 <tspan fill="#c53a2c" font-weight="600">4</tspan> 项风险 · 建议复核</text></g><rect data-ev="scan-ok" x="24" y="32" width="300" height="2" fill="#0a7950"/><rect data-ev="scan" x="396" y="32" width="300" height="2" fill="#2f5bd8"/></svg>
    </figure>

    <section class="lgp-caps" aria-label="能力构成">
      <div v-for="item in CHAIN" :key="item.title" class="lgp-cap">
        <span class="lgp-cap-ico" :style="{ background: item.bg, color: item.fg }">
          <component :is="item.icon" :size="20" :stroke-width="1.75" aria-hidden="true" />
        </span>
        <div>
          <b>{{ item.title }}</b>
          <span>{{ item.desc }}</span>
        </div>
      </div>
    </section>
  </aside>
</template>

<style scoped>
.lgp-hero {
  display: flex;
  flex-direction: column;
  justify-content: center;
  height: 100%;
  padding: 56px 64px;
  background: #f6f7fa;
}
.lgp-brand {
  display: flex;
  align-items: center;
  gap: 12px;
}
.lgp-brand-t b {
  display: block;
  font-size: 32px;
  font-weight: 600;
  letter-spacing: 0.02em;
  line-height: 1.25;
  color: #17202e;
}
.lgp-brand-t span {
  display: block;
  margin-top: 8px;
  color: #667386;
  font-size: 17px;
}
.lgp-witness {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin: 76px 0 70px;
}
.lgp-witness-svg {
  display: block;
  width: 100%;
  max-width: 940px;
  height: auto;
  filter: drop-shadow(0 20px 44px rgba(23, 34, 56, 0.1));
}
.lgp-caps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 32px 36px;
  max-width: 820px;
}
.lgp-cap {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}
.lgp-cap-ico {
  width: 42px;
  height: 42px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: 12px;
}
.lgp-cap b {
  display: block;
  color: #17202e;
  font-size: 15px;
  font-weight: 600;
}
.lgp-cap > div > span {
  display: block;
  margin-top: 3px;
  color: #667386;
  font-size: 12.5px;
}

/* 证据主视觉的检出动画：扫描线 → 逐项点亮 → 结果标签 */
.lgp-witness :deep([data-ev]) {
  opacity: 0;
}
.lgp-hero.playing .lgp-witness :deep([data-ev]) {
  animation: lgp-ev 0.5s cubic-bezier(0.16, 1, 0.3, 1) both;
}
.lgp-hero.playing .lgp-witness :deep([data-ev='scan']),
.lgp-hero.playing .lgp-witness :deep([data-ev='scan-ok']) {
  animation: lgp-scan 1.3s ease-in-out both;
}
@keyframes lgp-ev {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}
@keyframes lgp-scan {
  0% {
    opacity: 0;
    transform: translateY(0);
  }
  12% {
    opacity: 0.5;
  }
  85% {
    opacity: 0.5;
  }
  100% {
    opacity: 0;
    transform: translateY(230px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .lgp-witness :deep([data-ev]),
  .lgp-hero.playing .lgp-witness :deep([data-ev]) {
    animation: none;
    opacity: 1;
  }
}

@media (min-width: 1181px) and (max-height: 940px) {
  .lgp-hero {
    padding-top: 32px;
    padding-bottom: 32px;
  }
  .lgp-witness-svg {
    max-width: 660px;
  }
}
@media (max-width: 1180px) {
  .lgp-hero {
    padding: 42px 44px 38px;
  }
  .lgp-witness {
    margin: 44px 0 40px;
  }
  .lgp-caps {
    gap: 22px 24px;
  }
}
@media (max-width: 940px) {
  .lgp-hero {
    padding: 34px 28px 30px;
  }
  .lgp-witness {
    margin: 32px 0;
  }
  .lgp-witness-svg {
    max-width: 560px;
  }
  .lgp-caps {
    max-width: none;
  }
}
@media (max-width: 560px) {
  .lgp-hero {
    padding: 26px 20px 26px;
  }
  .lgp-brand-t b {
    font-size: 26px;
  }
  .lgp-brand-t span {
    font-size: 14px;
  }
  .lgp-caps {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 20px 20px;
  }
}
</style>
