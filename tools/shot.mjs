#!/usr/bin/env node
// 截图工具：登录后按指定分辨率截任意页面，顺带报出控制台报错与横向溢出。
// 不依赖任何包：用 Node 自带的 WebSocket 直接走 Chrome 调试协议。
//
//   node tools/shot.mjs projects@/projects report@/projects/a41c0f7e9b21/report
//   node tools/shot.mjs --both overview@/                 两档分辨率各截一张
//   node tools/shot.mjs --full p1@/projects/a41c0f7e9b21/analysis
//   node tools/shot.mjs --click "button[data-tab=report]" p1@/projects/a41c0f7e9b21/analysis
//   node tools/shot.mjs --base http://127.0.0.1:8765 overview@/
//   node tools/shot.mjs --dark overview@/
//   node tools/shot.mjs --settled overview@/        先把“打开时演示的分析”记成已完成
//   node tools/shot.mjs --click "button[data-tab=report]" p1@/projects/a41c0f7e9b21/analysis
//   node tools/shot.mjs --init "sessionStorage.setItem('x','1')" overview@/   页面脚本运行前先执行一段话
//
// 位置参数写法：名字@路径，路径省略时取名字同名路径。--size 宽x高 指定一档。

import { spawn } from 'node:child_process'
import { mkdirSync, rmSync, existsSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

const VALUE_FLAGS = new Set(['--out', '--base', '--size', '--click', '--eval', '--wait', '--user', '--password', '--chrome', '--init'])
/** 这些地址不需要登录：静态设计稿、没有登录体系的页面 */

const option = { both: false, full: false, dark: false, help: false, settled: false }
const positional = []
const argv = process.argv.slice(2)
for (let index = 0; index < argv.length; index += 1) {
  const item = argv[index]
  if (VALUE_FLAGS.has(item)) option[item.slice(2)] = argv[++index]
  else if (item === '--both') option.both = true
  else if (item === '--full') option.full = true
  else if (item === '--dark') option.dark = true
  else if (item === '--settled') option.settled = true
  else if (item === '--no-login') option.noLogin = true
  else if (item === '--audit') option.audit = true
  else if (item === '--help' || item === '-h') option.help = true
  else if (item.startsWith('--')) {
    console.error(`不认识的参数：${item}`)
    process.exit(1)
  } else positional.push(item)
}
if (option.help) {
  console.log('见文件开头的用法')
  process.exit(0)
}
const baseOption = option.base ?? 'http://localhost:5173'
const sizeOption = option.size ?? '1440x900'
const outOption = option.out ?? 'data/tmp/shots'
const waitOption = Number(option.wait ?? 1600)
const userOption = option.user ?? 'demo-admin'
const passwordOption = option.password ?? process.env.SBI_DEMO_PASSWORD ?? ''
const chromeOption =
  option.chrome ?? process.env.CHROME_PATH ?? join(homedir(), 'AppData', 'Local', 'ms-playwright', 'chromium-1234', 'chrome-win64', 'chrome.exe')

if (!positional.length) {
  console.error('至少给一个页面：名字@路径')
  process.exit(1)
}
if (!option.noLogin && !passwordOption) {
  console.error('请用 --password 或 SBI_DEMO_PASSWORD 提供本机验收账号密码；不要把密码写进脚本')
  process.exit(1)
}

const pages = positional.map((item) => {
  const at = item.indexOf('@')
  return at === -1
    ? { name: item.replace(/^\//, '').replaceAll('/', '-') || 'root', path: item.startsWith('/') ? item : `/${item}` }
    : { name: item.slice(0, at), path: item.slice(at + 1) }
})
const sizes = option.both ? ['1440x900', '1920x1080'] : [sizeOption]
const outDir = resolve(outOption)
mkdirSync(outDir, { recursive: true })

if (!existsSync(chromeOption)) {
  console.error(`找不到 Chrome：${chromeOption}`)
  process.exit(1)
}

/* ---------------------------------- 启动浏览器 ---------------------------------- */

const port = 9400 + Math.floor(Math.random() * 400)
const profile = join(tmpdir(), `sbi-shot-${process.pid}`)
const chrome = spawn(
  chromeOption,
  [
    '--headless=new',
    `--remote-debugging-port=${port}`,
    `--user-data-dir=${profile}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-gpu',
    '--hide-scrollbars',
    '--force-device-scale-factor=1',
    '--lang=zh-CN',
    'about:blank',
  ],
  { stdio: 'ignore' },
)

const sleep = (ms) => new Promise((resolve_) => setTimeout(resolve_, ms))

async function pageTarget() {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
      const page = list.find((item) => item.type === 'page')
      if (page) return page
    } catch {
      /* 还没起来 */
    }
    await sleep(250)
  }
  throw new Error('Chrome 没有起来')
}

/* ---------------------------------- 调试协议 ---------------------------------- */

function connect(url) {
  const socket = new WebSocket(url)
  let seq = 0
  const pending = new Map()
  const listeners = new Map()
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(event.data)
    if (message.id) {
      const waiter = pending.get(message.id)
      pending.delete(message.id)
      if (message.error) waiter.reject(new Error(message.error.message))
      else waiter.resolve(message.result)
      return
    }
    for (const listener of listeners.get(message.method) ?? []) listener(message.params)
  })
  const open = new Promise((resolve_, reject) => {
    socket.addEventListener('open', resolve_)
    socket.addEventListener('error', reject)
  })
  const send = async (method, params = {}) => {
    await open
    const id = ++seq
    const result = new Promise((resolve_, reject) => pending.set(id, { resolve: resolve_, reject }))
    socket.send(JSON.stringify({ id, method, params }))
    return result
  }
  return {
    send,
    on(method, listener) {
      listeners.set(method, [...(listeners.get(method) ?? []), listener])
    },
    close: () => socket.close(),
  }
}

/* ---------------------------------- 登录 ---------------------------------- */

async function login(base) {
  const response = await fetch(`${base}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ username: userOption, password: passwordOption }),
  })
  if (!response.ok) throw new Error(`登录没有成功：${response.status} ${await response.text()}`)
  const cookies = response.headers.getSetCookie?.() ?? []
  return cookies.map((line) => {
    const [pair, ...attributes] = line.split(';')
    const equal = pair.indexOf('=')
    const cookie = { name: pair.slice(0, equal).trim(), value: pair.slice(equal + 1).trim(), path: '/' }
    for (const attribute of attributes) {
      const [key, ...rest] = attribute.trim().split('=')
      if (key.toLowerCase() === 'path') cookie.path = rest[0] || '/'
    }
    return cookie
  })
}

/* ---------------------------------- 逐页截图 ---------------------------------- */

let failure = false

try {
  const target = await pageTarget()
  const cdp = connect(target.webSocketDebuggerUrl)
  const origin = new URL(baseOption)
  const cookies = option.noLogin ? [] : await login(baseOption)
  await cdp.send('Page.enable')
  await cdp.send('Runtime.enable')
  await cdp.send('Network.enable')
  for (const cookie of cookies) await cdp.send('Network.setCookie', { ...cookie, domain: origin.hostname })

  // 页面脚本运行前先执行：跳过首次引导；需要时把演示的分析记成已完成
  const now = Date.now()
  const settled = option.settled
    ? `sessionStorage.setItem('sbi:fixture-runs', JSON.stringify({ e5f7a1b9d038: { startedAt: ${now - 120000}, finishedAt: ${now - 60000} } }))`
    : ''
  await cdp.send('Page.addScriptToEvaluateOnNewDocument', {
    source: `try { localStorage.setItem('sbi:onboarded', '1'); localStorage.setItem('sbi:onboarded:v2', '1') } catch {} ${settled} ${option.init ?? ''}`,
  })

  for (const { name, path } of pages) {
    for (const size of sizes) {
      const [width, height] = size.split('x').map(Number)
      const problems = []
      cdp.on('Runtime.exceptionThrown', (params) => problems.push(`异常：${params.exceptionDetails.exception?.description ?? params.exceptionDetails.text}`.split('\n')[0]))
      cdp.on('Log.entryAdded', (params) => {
        if (params.entry.level === 'error') problems.push(`报错：${params.entry.text}`.slice(0, 200))
      })
      await cdp.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
      await cdp.send('Network.clearBrowserCache')
      await cdp.send('Page.navigate', { url: `${baseOption}${path}` })
      await sleep(waitOption)
      if (option.dark) {
        await cdp.send('Runtime.evaluate', { expression: "localStorage.setItem('sbi:theme','dark')" })
        await cdp.send('Page.reload')
        await sleep(waitOption)
      }
      if (option.eval) {
        await cdp.send('Runtime.evaluate', { expression: option.eval, awaitPromise: true })
        await sleep(500)
      }
      if (option.click) {
        const clicked = await cdp.send('Runtime.evaluate', {
          expression: `(() => { const el = document.querySelector(${JSON.stringify(option.click)}); if (!el) return 'not-found'; el.click(); return 'ok' })()`,
        })
        if (clicked.result.value !== 'ok') problems.push(`没有找到要点的元素：${option.click}`)
        await sleep(900)
      }
      const metrics = await cdp.send('Page.getLayoutMetrics')
      const content = metrics.cssContentSize
      const layout = await cdp.send('Runtime.evaluate', {
        expression: `JSON.stringify({
          overflow: document.documentElement.scrollWidth - window.innerWidth,
          height: document.documentElement.scrollHeight,
          landed: location.pathname + location.search,
          title: document.title,
        })`,
      })
      const info = JSON.parse(layout.result.value)
      if (info.overflow > 1) problems.push(`横向溢出 ${info.overflow}px`)
      if (option.audit) {
        // 溢出审计：横向溢出、文字被裁、元素越出视口右边界。逐个元素量，不看截图
        const probe = await cdp.send('Runtime.evaluate', {
          expression: `(() => {
            const out = [];
            const main = document.querySelector('main') || document.body;
            if (main.scrollWidth > main.clientWidth + 2) out.push('page-hscroll ' + main.scrollWidth + '>' + main.clientWidth);
            for (const el of document.querySelectorAll('main *')) {
              const style = getComputedStyle(el);
              if (style.display === 'none' || style.visibility === 'hidden') continue;
              if (el.closest('[class*="overflow-x-auto"]')) continue;
              const rect = el.getBoundingClientRect();
              if (rect.width < 4 || rect.height < 4) continue;
              const text = (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 36);
              if (!text) continue;
              if (style.textOverflow === 'ellipsis' || style.overflowX === 'auto' || style.overflowX === 'scroll') continue;
              if (el.scrollWidth > el.clientWidth + 3) {
                out.push('clipped ' + el.tagName + ' ' + el.scrollWidth + '>' + el.clientWidth + ' :: ' + text);
              }
              if (rect.right > window.innerWidth + 2) {
                out.push('off-right right=' + Math.round(rect.right) + ' ' + el.tagName + ' :: ' + text);
              }
            }
            return JSON.stringify(out.slice(0, 20));
          })()`,
        })
        const found = JSON.parse(probe.result.value || '[]')
        if (found.length) {
          const unique = [...new Set(found)]
          console.log(`${name}  ${info.landed}  问题 ${unique.length}`)
          for (const line of unique) console.log('   ', line)
          failure = true
        } else {
          console.log(`${name}  ${info.landed}  无溢出`)
        }
        continue
      }
      const full = option.full
      if (full) {
        // 页面是“外壳固定高、内容区内部滚动”。先把内容区解开，再把视口撑高到内容高度
        await cdp.send('Runtime.evaluate', {
          expression: `(() => {
            document.querySelectorAll('#app, #app > div, main').forEach((el) => {
              el.style.overflow = 'visible';
              el.style.height = 'auto';
              el.style.maxHeight = 'none';
            });
            document.body.style.overflow = 'visible';
          })()`,
        })
        await sleep(300)
        const height2 = await cdp.send('Runtime.evaluate', { expression: 'document.documentElement.scrollHeight', returnByValue: true })
        const target = Math.min(6000, Math.max(height, Math.ceil(height2.result.value || height)))
        if (target > height) {
          await cdp.send('Emulation.setDeviceMetricsOverride', { width, height: target, deviceScaleFactor: 1, mobile: false })
          await sleep(500)
        }
      }
      const shot = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
      const file = join(outDir, `${name}${option.dark ? '-dark' : ''}-${size}${full ? '-full' : ''}.png`)
      const { writeFileSync } = await import('node:fs')
      writeFileSync(file, Buffer.from(shot.data, 'base64'))
      const unique = [...new Set(problems)]
      console.log(`${file}  ${info.landed}  高 ${Math.round(content.height)}px  ${unique.length ? `\n  ${unique.join('\n  ')}` : '无报错'}`)
      if (unique.length) failure = true
    }
  }
  cdp.close()
} catch (error) {
  console.error(error.message)
  failure = true
} finally {
  chrome.kill()
  await sleep(400)
  try {
    rmSync(profile, { recursive: true, force: true })
  } catch {
    /* 临时目录占着就留着 */
  }
}
process.exit(failure ? 1 : 0)
