/** 去掉左侧竖向色条（AI 味装饰），改用底色与字重表达层级。按行匹配，避免注释文字差异。 */
import { readFileSync, writeFileSync } from 'node:fs'

function stripLine(file, needle) {
  const lines = readFileSync(file, 'utf8').split('\n')
  const kept = lines.filter((line) => !line.includes(needle))
  if (kept.length === lines.length) throw new Error(`no line with ${needle} in ${file}`)
  writeFileSync(file, kept.join('\n'))
  console.log('stripped', file, lines.length - kept.length, 'line(s)')
}

stripLine('src/views/ProjectsView.vue', 'w-[3px] rounded-full')
stripLine('src/components/overview/MetricBand.vue', 'absolute inset-y-0 left-0 w-[3px]')
