/** 交付整理：把演示包里的 PPT 引用指向路演版，并把预览图换成新版本。 */
import { copyFileSync, existsSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const DECK = 'docs/慧眼识标-产品介绍-路演版.pptx'
const TARGET_DIR = 'docs/演示包/03-产品介绍'
const TARGET = join(TARGET_DIR, '慧眼识标-产品介绍-路演版.pptx')

if (!existsSync(DECK)) throw new Error('roadshow deck missing')
copyFileSync(DECK, TARGET)
console.log('copied deck into demo package')

// 旧预览图与旧 PDF 清掉，避免和新版混用
for (const name of readdirSync(TARGET_DIR)) {
  if (name === '慧眼识标-产品介绍-路演版.pptx') continue
  if (/\.(png|pdf)$/i.test(name) || name === '慧眼识标-产品介绍.pptx') {
    rmSync(join(TARGET_DIR, name), { recursive: true, force: true })
    console.log('removed stale', name)
  }
}
const preview = join(TARGET_DIR, '逐页预览')
if (existsSync(preview)) {
  rmSync(preview, { recursive: true, force: true })
  console.log('removed stale preview dir')
}

const readme = 'docs/演示包/README.md'
let text = readFileSync(readme, 'utf8')
text = text
  .replace(/慧眼识标-产品介绍\.pptx\s+18 页，对外汇报用，可直接编辑/g, '慧眼识标-产品介绍-路演版.pptx  11 页，路演用，基于集团母版，可直接编辑')
  .replace(/慧眼识标-产品介绍\.pdf\s+同内容的 PDF，发给对方看不会掉版式/g, '慧眼识标-产品介绍-路演版.pdf  同内容的 PDF，发给对方看不会掉版式')
  .replace(/打开 `03-产品介绍\/慧眼识标-产品介绍\.pptx`。18 页，顺序是：/g, '打开 `03-产品介绍/慧眼识标-产品介绍-路演版.pptx`。11 页，顺序是：')
writeFileSync(readme, text)
console.log('README updated')
