/** 登录页右侧：删掉与左侧重复的系统名，调整分栏比例；左栏主视觉左对齐并收窄。 */
import { readFileSync, writeFileSync } from 'node:fs'

let view = readFileSync('src/views/LoginView.vue', 'utf8').replace(/\r\n/g, '\n')
const block = view.match(/\s*<!-- 右上角[\s\S]*?<\/p>\n/)
if (!block) throw new Error('duplicate paragraph block not found')
view = view.replace(block[0], '\n')
view = view.replace('lg:grid-cols-[52fr_48fr]', 'lg:grid-cols-[56fr_44fr]')
view = view.replace('<!-- 左：示波屏上的关系网络与产品介绍 -->', '<!-- 左：产品门面：双页对照与六项能力 -->')
writeFileSync('src/views/LoginView.vue', view)

let scope = readFileSync('src/components/login/LoginScope.vue', 'utf8').replace(/\r\n/g, '\n')
scope = scope.replace(
  'flex flex-1 items-center justify-center py-[clamp(16px,3vh,32px)]',
  'flex flex-1 items-center py-[clamp(16px,3vh,32px)]',
)
scope = scope.replace('max-w-[680px]', 'max-w-[640px]')
writeFileSync('src/components/login/LoginScope.vue', scope)
console.log('login tweaks applied')
