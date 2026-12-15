/** 登录左栏：主视觉放大并水平居中，与右侧登录卡形成对称视觉重心。 */
import { readFileSync, writeFileSync } from 'node:fs'
const f = 'src/components/login/LoginScope.vue'
let s = readFileSync(f, 'utf8').replace(/\r\n/g, '\n')
const edits = [
  ['flex flex-1 items-center py-[clamp(16px,3vh,32px)]', 'flex flex-1 flex-col items-center justify-center py-[clamp(16px,3vh,32px)]'],
  ['class="w-full max-w-[640px]"', 'class="w-full max-w-[720px]"'],
  ['<header class="shrink-0 pt-2">', '<header class="w-full shrink-0 pt-2">'],
  ['<section class="shrink-0 border-t border-border pt-5" aria-label="能力构成">', '<section class="w-full shrink-0 border-t border-border pt-5" aria-label="能力构成">'],
]
for (const [a, b] of edits) {
  const n = s.split(a).length - 1
  if (n !== 1) throw new Error(`expect 1 got ${n}: ${a.slice(0, 50)}`)
  s = s.split(a).join(b)
}
writeFileSync(f, s)
console.log('login scope centered')
