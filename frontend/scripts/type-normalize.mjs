/** 第1批：消除小于 12px 的文字，并把零碎字号归到 tokens 的四档。 */
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const ROOT = 'src'
const files = []
const walk = (dir) => {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    const st = statSync(p)
    if (st.isDirectory()) walk(p)
    else if (/\.(vue|css|ts)$/.test(p)) files.push(p)
  }
}
walk(ROOT)

// 小于 12px 一律提到 12；零碎值并入 12 / 13 / 15
const MAP = [
  ['text-[9px]', 'text-[12px]'],
  ['text-[10px]', 'text-[12px]'],
  ['text-[11px]', 'text-[12px]'],
  ['text-[11.5px]', 'text-[12px]'],
  ['text-[12.5px]', 'text-[13px]'],
  ['text-[13.5px]', 'text-[13px]'],
  ['text-[14px]', 'text-[15px]'],
]
let touched = 0
let total = 0
for (const file of files) {
  let s = readFileSync(file, 'utf8')
  const before = s
  for (const [a, b] of MAP) {
    if (!s.includes(a)) continue
    total += s.split(a).length - 1
    s = s.split(a).join(b)
  }
  if (s !== before) {
    writeFileSync(file, s)
    touched += 1
    console.log('updated', file)
  }
}
console.log(`files=${touched} replacements=${total}`)
