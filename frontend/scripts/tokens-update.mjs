/** 第1批：把设计令牌换成新的视觉语言（慧眼蓝主色、风险色降饱和、中性侧栏、控件圆角 6）。 */
import { readFileSync, writeFileSync } from 'node:fs'
const f = 'src/tokens.css'
let s = readFileSync(f, 'utf8').replace(/\r\n/g, '\n')
const cut = s.indexOf('.dark {')
if (cut < 0) throw new Error('dark block not found')
let light = s.slice(0, cut)
let dark = s.slice(cut)

const lightEdits = [
  ['--primary: #16306e; /* 主色藏青：按钮、链接、选中态 */', '--primary: #2f5bd8; /* 主色慧眼蓝：按钮、链接、选中态 */'],
  ['--primary-hover: #0f2460;', '--primary-hover: #2447b8;'],
  ['--primary-soft: #e9eef9; /* 主色浅底：选中行、标签底 */', '--primary-soft: #edf1fd; /* 主色浅底：选中行、标签底 */'],
  ['--brand: #16306e; /* 旧名保留给老页面，值同主色 */', '--brand: #2f5bd8; /* 旧名保留给老页面，值同主色 */'],
  ['--brand-soft: #e9eef9;', '--brand-soft: #edf1fd;'],
  ['--ring: #16306e;', '--ring: #2f5bd8;'],
  ['--background: #f3f4f7;', '--background: #f5f6f8;'],
  ['--foreground: #14181f; /* 正文 */', '--foreground: #17202e; /* 正文 */'],
  ['--card-foreground: #14181f;', '--card-foreground: #17202e;'],
  ['--popover-foreground: #14181f;', '--popover-foreground: #17202e;'],
  ['--secondary-foreground: #14181f;', '--secondary-foreground: #17202e;'],
  ['--accent-foreground: #14181f;', '--accent-foreground: #17202e;'],
  ['--sidebar: #0f1c3a;', '--sidebar: #1c2536;'],
  ['--sidebar-foreground: #a9b5d2;', '--sidebar-foreground: #97a3b8;'],
  ['--sidebar-primary: var(--gold-bright);', '--sidebar-primary: #ffffff;'],
  ['--sidebar-primary-foreground: #0f1c3a;', '--sidebar-primary-foreground: #1c2536;'],
  ['--ink: #12224a;', '--ink: #141c2b;'],
  ['--ink-2: #1a2d5c;', '--ink-2: #1d2739;'],
  ['--ink-border: #2b3f76;', '--ink-border: #26324a;'],
  ['--tone-high: #b42318;', '--tone-high: #b02a23;'],
  ['--tone-high-bg: #fef3f2;', '--tone-high-bg: #fbf0ee;'],
  ['--tone-high-border: #fecdca;', '--tone-high-border: #eccac5;'],
  ['--tone-high-solid: #d92d20;', '--tone-high-solid: #c53a2c;'],
  ['--tone-suspect: #b54708;', '--tone-suspect: #a05a05;'],
  ['--tone-suspect-bg: #fffaeb;', '--tone-suspect-bg: #fdf6e9;'],
  ['--tone-suspect-border: #fedf89;', '--tone-suspect-border: #ecd9a8;'],
  ['--tone-suspect-solid: #f79009;', '--tone-suspect-solid: #bd8616;'],
  ['--tone-watch: #0e7090;', '--tone-watch: #0e6d85;'],
  ['--tone-watch-bg: #ecfdff;', '--tone-watch-bg: #edf9fb;'],
  ['--tone-watch-border: #cff9fe;', '--tone-watch-border: #b8dfe6;'],
  ['--tone-watch-solid: #06aed4;', '--tone-watch-solid: #159bb6;'],
  ['--tone-ok: #067647;', '--tone-ok: #0a7950;'],
  ['--tone-ok-bg: #ecfdf3;', '--tone-ok-bg: #edf9f2;'],
  ['--tone-ok-border: #abefc6;', '--tone-ok-border: #acdcc3;'],
  ['--tone-ok-solid: #12b76a;', '--tone-ok-solid: #149463;'],
  ['--tone-pending: #475467;', '--tone-pending: #4c596b;'],
  ['--tone-pending-border: #e4e7ec;', '--tone-pending-border: #dce1e7;'],
  ['--tone-pending-solid: #98a2b3;', '--tone-pending-solid: #8c99a9;'],
  ['--radius: 8px;', '--radius: 6px;'],
]
for (const [a, b] of lightEdits) {
  const n = light.split(a).length - 1
  if (n !== 1) throw new Error(`light expect 1 got ${n}: ${a.slice(0, 60)}`)
  light = light.split(a).join(b)
}

const darkEdits = [
  ['--primary: #a9c0f5;', '--primary: #8fadf5;'],
  ['--primary-hover: #c0d1f8;', '--primary-hover: #a9c0f5;'],
  ['--brand: #a9c0f5;', '--brand: #8fadf5;'],
  ['--ring: #a9c0f5;', '--ring: #8fadf5;'],
  ['--sidebar: #0b1222;', '--sidebar: #121a26;'],
  ['--sidebar-primary: var(--gold-bright);', '--sidebar-primary: #ffffff;'],
  ['--sidebar-primary-foreground: #0b1222;', '--sidebar-primary-foreground: #121a26;'],
]
for (const [a, b] of darkEdits) {
  const n = dark.split(a).length - 1
  if (n !== 1) throw new Error(`dark expect 1 got ${n}: ${a.slice(0, 60)}`)
  dark = dark.split(a).join(b)
}
writeFileSync(f, light + dark)
console.log('tokens updated:', lightEdits.length + darkEdits.length, 'edits')
