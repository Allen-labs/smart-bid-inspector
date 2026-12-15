/** 清掉去掉色条后不再使用的常量。 */
import { readFileSync, writeFileSync } from 'node:fs'

function cutBlock(file, startNeedle, endNeedle) {
  const s = readFileSync(file, 'utf8')
  const a = s.indexOf(startNeedle)
  if (a < 0) throw new Error(`start not found in ${file}`)
  const b = s.indexOf(endNeedle, a)
  if (b < 0) throw new Error(`end not found in ${file}`)
  writeFileSync(file, s.slice(0, a) + s.slice(b + endNeedle.length))
  console.log('cut', file)
}

cutBlock(
  'src/components/overview/MetricBand.vue',
  'const HERO_DOT: Record<string, string> = {',
  "  ok: 'bg-grade-ok-solid',\n}\n",
)

cutBlock(
  'src/views/ProjectsView.vue',
  "const rowEdge = (item: ProjectCard): string =>",
  "?? EDGE.pending))\n",
)
